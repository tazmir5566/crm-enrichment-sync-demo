"""Regenerates docs/sample-output.svg from this repository's own code and synthetic data (no network, no randomness)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.brand_svg import sample_output  # noqa: E402

import csv
import json

from crm_sync.adapters import MockCRM
from crm_sync.plan import build_plan, summarize


def data():
    with open(ROOT / "data/incoming.csv", newline="", encoding="utf-8") as f:
        inc = list(csv.DictReader(f))
    mapping = json.loads((ROOT / "data/mapping.json").read_text(encoding="utf-8"))
    s = summarize(build_plan(inc, MockCRM(ROOT / "data/mock_crm.json").all_records(), mapping))
    return dict(title="Dry-run plan summary", source_note="mock CRM, manual_review policy",
                stats=[("Incoming rows", len(inc)), ("Would create", s["create"]), ("Would update", s["update"]), ("Held for a person", s["conflict"])],
                bars=[(k, s[k]) for k in ("create", "update", "skip", "conflict", "reject")], bars_title="Planned action per incoming row (nothing written)")


def build():
    return sample_output(**data())


if __name__ == "__main__":
    (ROOT / "docs" / "sample-output.svg").write_text(build(), encoding="utf-8")
    print("wrote docs/sample-output.svg")
