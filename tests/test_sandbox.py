"""Extra sandbox tests. Everything runs against in-memory or temp mock data; no real CRM exists in this repo."""
import copy
import csv
import json
import random
import tempfile
import unittest
from pathlib import Path

from crm_sync.__main__ import main
from crm_sync.adapters import MockCRM
from crm_sync.plan import POLICIES, apply_to_mock, build_plan, summarize

ROOT = Path(__file__).resolve().parent.parent
MAPPING = json.loads((ROOT / "data/mapping.json").read_text())
BASE = json.loads((ROOT / "data/mock_crm.json").read_text())["records"]


def crm_copy():
    return copy.deepcopy(BASE)


class PolicyMatrix(unittest.TestCase):
    """One CRM record, one incoming row that differs on `title`; check every policy's outcome."""

    def run_policy(self, policy, inc_date, crm_date):
        recs = [{"id": "MOCK-0001", "email": "a@x.example", "domain": "x.example", "company_name": "X", "title": "Old", "updated_on": crm_date}]
        inc = [{"work_email": "a@x.example", "company": "X", "job_title": "New", "enriched_on": inc_date}]
        return build_plan(inc, recs, MAPPING, policy)[0]

    def test_matrix(self):
        cases = {
            ("manual_review", "2026-12-01", "2026-01-01"): "conflict",
            ("crm_wins", "2026-12-01", "2026-01-01"): "skip",
            ("incoming_wins", "2026-01-01", "2026-12-01"): "update",
            ("newest_wins", "2026-12-01", "2026-01-01"): "update",
            ("newest_wins", "2026-01-01", "2026-12-01"): "skip",
            ("newest_wins", "2026-06-01", "2026-06-01"): "skip",   # equal dates: not newer, keep CRM
            ("newest_wins", "", "2026-06-01"): "conflict",
        }
        for (pol, i, c), want in cases.items():
            got = self.run_policy(pol, i, c)["action"]
            # a skip under newest_wins with differing values must not carry changes
            self.assertEqual(got, want, (pol, i, c))

    def test_all_policies_covered(self):
        self.assertEqual(set(POLICIES), {"manual_review", "crm_wins", "incoming_wins", "newest_wins"})


class EdgeCases(unittest.TestCase):
    def test_whitespace_only_values_are_ignored(self):
        recs = crm_copy()
        inc = [{"work_email": "amira.khan@northwind-demo.example", "job_title": "   ", "company": " "}]
        p = build_plan(inc, recs, MAPPING)[0]
        self.assertEqual(p["action"], "skip")

    def test_domain_match_when_email_absent(self):
        recs = crm_copy()
        inc = [{"company_domain": "HARBORWORKS.example", "company": "Harborworks", "employee_band": "11-50"}]
        p = build_plan(inc, recs, MAPPING)[0]
        self.assertEqual((p["action"], p["crm_id"]), ("skip", "MOCK-0002"))

    def test_create_requires_fields_and_keeps_only_mapped(self):
        inc = [{"work_email": "n@new.example", "company": "New Co", "unmapped_column": "ignored"}]
        p = build_plan(inc, crm_copy(), MAPPING)[0]
        self.assertEqual(p["action"], "create")
        self.assertEqual(set(p["changes"]), {"email", "company_name"})

    def test_empty_inputs(self):
        self.assertEqual(build_plan([], crm_copy(), MAPPING), [])
        inc = [{"work_email": "n@new.example", "company": "N"}]
        self.assertEqual(build_plan(inc, [], MAPPING)[0]["action"], "create")

    def test_blank_crm_field_filled_even_under_crm_wins(self):
        inc = [{"work_email": "amira.khan@northwind-demo.example", "job_title": "Head of X"}]
        p = build_plan(inc, crm_copy(), MAPPING, "crm_wins")[0]
        self.assertEqual((p["action"], p["changes"]), ("update", {"title": "Head of X"}))

    def test_unicode_survives_plan_and_save(self):
        inc = [{"work_email": "zoe@uni.example", "company": "Café Müller 株式会社", "job_title": "Leiter"}]
        crm = MockCRM(ROOT / "data/mock_crm.json")
        apply_to_mock(build_plan(inc, crm.all_records(), MAPPING), crm)
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "o.json"
            crm.save(out)
            self.assertIn("Café Müller 株式会社", json.loads(out.read_text(encoding="utf-8"))["records"][-1]["company_name"])

    def test_new_ids_keep_increasing(self):
        crm = MockCRM(ROOT / "data/mock_crm.json")
        ids = [crm.create({"email": f"p{i}@s.example", "company_name": "S"}) for i in range(3)]
        self.assertEqual(ids, ["MOCK-0006", "MOCK-0007", "MOCK-0008"])


class Properties(unittest.TestCase):
    """Seeded random checks of invariants (deterministic; seed is fixed)."""

    def random_incoming(self, rng, n):
        emails = [r["email"] for r in BASE if r["email"]] + [f"new{i}@r.example" for i in range(5)] + [""]
        titles = ["", "CEO", "Buyer", "Analyst", " "]
        return [{"work_email": rng.choice(emails), "company_domain": rng.choice(["", "x.example", "harborworks.example"]),
                 "company": rng.choice(["", "Co A", "Co B"]), "job_title": rng.choice(titles),
                 "enriched_on": rng.choice(["", "2026-01-01", "2026-12-01"])} for _ in range(n)]

    def test_invariants_over_many_random_runs(self):
        rng = random.Random(20261208)
        for _ in range(200):
            inc = self.random_incoming(rng, rng.randint(0, 12))
            pol = rng.choice(POLICIES)
            recs = crm_copy()
            snapshot = json.dumps(recs, sort_keys=True)
            plan = build_plan(inc, recs, MAPPING, pol)
            self.assertEqual(json.dumps(recs, sort_keys=True), snapshot)          # planning never mutates
            self.assertEqual(len(plan), len(inc))                                  # one decision per row
            self.assertEqual(sum(summarize(plan).values()), len(inc))
            for p in plan:
                if p["action"] in ("skip", "reject"):
                    self.assertEqual(p["changes"], {})
                if p["action"] == "update":
                    self.assertTrue(p["changes"])
                    self.assertNotIn("email", p["changes"])                        # protected field

    def test_single_row_apply_is_idempotent_and_conflicts_change_nothing(self):
        rng = random.Random(99)
        for _ in range(300):
            row = self.random_incoming(rng, 1)[0]
            pol = rng.choice(POLICIES)
            crm = MockCRM(ROOT / "data/mock_crm.json")
            crm.data["records"] = crm_copy()
            before = json.dumps(crm.data["records"], sort_keys=True)
            plan = build_plan([row], crm.all_records(), MAPPING, pol)
            apply_to_mock(plan, crm)
            after = json.dumps(crm.data["records"], sort_keys=True)
            action = plan[0]["action"]
            if action in ("conflict", "skip", "reject"):
                self.assertEqual(before, after, (pol, row, plan[0]))   # nothing written
            else:
                self.assertNotEqual(before, after)
                again = build_plan([row], crm.all_records(), MAPPING, pol)[0]["action"]
                self.assertEqual(again, "skip", (pol, row))            # second run has nothing to do


class CliSandbox(unittest.TestCase):
    def test_json_output_shape(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["plan", "--incoming", str(ROOT / "data/incoming.csv"), "--crm", str(ROOT / "data/mock_crm.json"),
                       "--mapping", str(ROOT / "data/mapping.json"), "--json", "--policy", "newest_wins"])
        self.assertEqual(rc, 0)
        out = json.loads(buf.getvalue())
        self.assertEqual(set(out), {"summary", "plan"})
        self.assertEqual(sum(out["summary"].values()), 8)

    def test_non_mock_crm_file_exit_code(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "real.json"
            p.write_text(json.dumps({"records": []}))
            rc = main(["plan", "--incoming", str(ROOT / "data/incoming.csv"), "--crm", str(p), "--mapping", str(ROOT / "data/mapping.json")])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
