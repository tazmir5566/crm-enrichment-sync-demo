import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from crm_sync.__main__ import main
from crm_sync.adapters import LiveCRM, LiveWritesRefused, MockCRM
from crm_sync.plan import apply_to_mock, build_plan, summarize

ROOT = Path(__file__).resolve().parent.parent
MAPPING = json.loads((ROOT / "data/mapping.json").read_text())
CRM = ROOT / "data/mock_crm.json"


def incoming():
    with open(ROOT / "data/incoming.csv", newline="") as f:
        return list(csv.DictReader(f))


def plan(policy="manual_review", inc=None, recs=None):
    return build_plan(inc if inc is not None else incoming(),
                      recs if recs is not None else MockCRM(CRM).all_records(), MAPPING, policy)


class Planning(unittest.TestCase):
    def test_summary_for_demo_data(self):
        self.assertEqual(summarize(plan()), {"create": 1, "update": 1, "skip": 2, "conflict": 2, "reject": 2})

    def test_fills_blank_without_conflict(self):
        p = plan()[0]
        self.assertEqual((p["action"], p["crm_id"]), ("update", "MOCK-0001"))
        self.assertEqual(p["changes"], {"title": "Head of Logistics"})

    def test_manual_review_flags_differences(self):
        p = plan()[1]
        self.assertEqual(p["action"], "conflict")
        self.assertEqual(p["conflicts"]["title"]["crm"], "Ops Lead")
        self.assertEqual(p["changes"], {})

    def test_crm_wins_keeps_existing(self):
        self.assertEqual(plan("crm_wins")[1]["action"], "skip")

    def test_incoming_wins_overwrites(self):
        p = plan("incoming_wins")[1]
        self.assertEqual((p["action"], p["changes"]), ("update", {"title": "Operations Director"}))

    def test_newest_wins_uses_dates(self):
        self.assertEqual(plan("newest_wins")[1]["action"], "update")  # incoming 2026-12-02 > crm 2026-11-20
        recs = MockCRM(CRM).all_records()
        recs[1]["updated_on"] = "2026-12-31"
        self.assertEqual(plan("newest_wins", recs=recs)[1]["action"], "skip")  # crm is newer: not overwritten
        recs[1]["updated_on"] = ""
        self.assertEqual(plan("newest_wins", recs=recs)[1]["action"], "conflict")  # date missing: ask a person

    def test_protected_field_never_overwritten(self):
        recs = MockCRM(CRM).all_records()
        inc = [{"work_email": "AMIRA.KHAN@northwind-demo.example", "company_domain": "northwind-demo.example", "company": "Northwind Demo"}]
        self.assertEqual(plan(inc=inc, recs=recs)[0]["action"], "skip")  # case-insensitive match, nothing differs
        recs[0]["email"] = "old@northwind-demo.example"
        inc = [{"work_email": "amira.khan@northwind-demo.example", "company_domain": "northwind-demo.example"}]
        p = plan("incoming_wins", inc, recs)[0]
        self.assertEqual(p["action"], "conflict")
        self.assertEqual(p["conflicts"]["email"]["why"], "field is protected")

    def test_ambiguous_match_is_conflict_not_guess(self):
        p = plan()[4]
        self.assertEqual(p["action"], "conflict")
        self.assertIn("MOCK-0004", p["reason"])
        self.assertIn("MOCK-0005", p["reason"])

    def test_duplicate_incoming_rows(self):
        self.assertEqual(plan()[5]["action"], "skip")

    def test_reject_reasons(self):
        p = plan()
        self.assertIn("no match key", p[6]["reason"])
        self.assertIn("company_name", p[7]["reason"])

    def test_unknown_policy(self):
        with self.assertRaises(ValueError):
            plan("overwrite_everything")

    def test_planning_does_not_mutate_inputs(self):
        recs = MockCRM(CRM).all_records()
        before = json.dumps(recs, sort_keys=True)
        plan(recs=recs)
        self.assertEqual(before, json.dumps(recs, sort_keys=True))


class Adapters(unittest.TestCase):
    def test_live_adapter_refuses(self):
        with self.assertRaises(LiveWritesRefused):
            LiveCRM("https://example.invalid", token="x")

    def test_non_mock_file_refused(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "crm.json"
            f.write_text(json.dumps({"records": []}))
            with self.assertRaises(ValueError):
                MockCRM(f)

    def test_apply_only_on_mock(self):
        class Fake:
            name = "live"
            writes_allowed = True
        with self.assertRaises(PermissionError):
            apply_to_mock(plan(), Fake())

    def test_apply_create_and_update(self):
        crm = MockCRM(CRM)
        done = apply_to_mock(plan(), crm)
        self.assertEqual(done, [("update", "MOCK-0001"), ("create", "MOCK-0006")])
        recs = {r["id"]: r for r in crm.all_records()}
        self.assertEqual(recs["MOCK-0001"]["title"], "Head of Logistics")
        self.assertEqual(recs["MOCK-0006"]["email"], "new.person@quietmeadow.example")
        self.assertEqual(recs["MOCK-0002"]["title"], "Ops Lead")  # conflict left alone
        self.assertEqual(recs["MOCK-0004"]["employee_band"], "")  # ambiguous match left alone

    def test_second_plan_after_apply_is_idempotent(self):
        crm = MockCRM(CRM)
        apply_to_mock(plan(), crm)
        again = summarize(build_plan(incoming(), crm.all_records(), MAPPING))
        self.assertEqual((again["create"], again["update"]), (0, 0))


class Cli(unittest.TestCase):
    def args(self, *extra):
        return ["--incoming", str(ROOT / "data/incoming.csv"), "--crm", str(CRM), "--mapping", str(ROOT / "data/mapping.json"), *extra]

    def test_plan_does_not_touch_file(self):
        before = CRM.read_bytes()
        self.assertEqual(main(["plan", *self.args()]), 0)
        self.assertEqual(CRM.read_bytes(), before)

    def test_apply_mock_writes_copy_only(self):
        before = CRM.read_bytes()
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "after.json"
            self.assertEqual(main(["apply-mock", *self.args("--out", str(out))]), 0)
            self.assertEqual(len(json.loads(out.read_text())["records"]), 6)
            self.assertEqual(main(["apply-mock", *self.args("--out", str(CRM))]), 2)
        self.assertEqual(CRM.read_bytes(), before)


class NoNetwork(unittest.TestCase):
    def test_source_has_no_network_or_http_clients(self):
        for p in (ROOT / "crm_sync").glob("*.py"):
            src = p.read_text()
            for bad in ("import socket", "urllib.request", "import requests", "http.client", "smtplib", "import ssl"):
                self.assertNotIn(bad, src, f"{p.name}: {bad}")


if __name__ == "__main__":
    unittest.main()
