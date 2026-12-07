import argparse
import csv
import json
import sys
from pathlib import Path

from .adapters import LiveWritesRefused, MockCRM
from .plan import POLICIES, apply_to_mock, build_plan, summarize


def _load(a):
    with open(a.incoming, newline="", encoding="utf-8") as f:
        inc = list(csv.DictReader(f))
    mapping = json.loads(Path(a.mapping).read_text(encoding="utf-8"))
    crm = MockCRM(a.crm)
    return inc, mapping, crm


def main(argv=None):
    ap = argparse.ArgumentParser(prog="crm_sync")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "apply-mock"):
        p = sub.add_parser(name)
        p.add_argument("--incoming", required=True)
        p.add_argument("--crm", required=True, help="mock CRM JSON file (must contain \"_mock\": true)")
        p.add_argument("--mapping", required=True)
        p.add_argument("--policy", default="manual_review", choices=POLICIES)
        p.add_argument("--json", action="store_true")
        if name == "apply-mock":
            p.add_argument("--out", required=True, help="write the updated mock CRM here, never in place")
    a = ap.parse_args(argv)
    try:
        inc, mapping, crm = _load(a)
        plan = build_plan(inc, crm.all_records(), mapping, a.policy)
        if a.cmd == "apply-mock":
            if Path(a.out).resolve() == Path(a.crm).resolve():
                raise ValueError("--out must differ from --crm")
            done = apply_to_mock(plan, crm)
            crm.save(a.out)
            print(f"applied {len(done)} change(s) to the MOCK CRM copy {a.out}")
    except (ValueError, LiveWritesRefused, FileNotFoundError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps({"summary": summarize(plan), "plan": plan}, indent=2, sort_keys=True))
    else:
        print("DRY RUN - nothing was written" if a.cmd == "plan" else "")
        for p in plan:
            line = f"row {p['row']:>2} {p['action']:<8} {p['identity']:<34} {p['reason']}"
            print(line)
            for f, c in p.get("conflicts", {}).items():
                print(f"          conflict on {f}: crm={c['crm']!r} incoming={c['incoming']!r} ({c['why']})")
        print("summary:", json.dumps(summarize(plan), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
