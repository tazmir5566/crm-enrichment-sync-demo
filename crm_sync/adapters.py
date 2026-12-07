import json
from pathlib import Path


class LiveWritesRefused(RuntimeError):
    pass


class CRMAdapter:
    name = "base"
    writes_allowed = False

    def all_records(self):  # pragma: no cover - interface
        raise NotImplementedError

    def create(self, rec):  # pragma: no cover
        raise NotImplementedError

    def update(self, rec_id, changes):  # pragma: no cover
        raise NotImplementedError


class MockCRM(CRMAdapter):
    """A JSON file standing in for a CRM. The only adapter that can be written to."""

    name = "mock"
    writes_allowed = True

    def __init__(self, path):
        self.path = Path(path)
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        if self.data.get("_mock") is not True:
            raise ValueError("refusing to treat a file as a mock CRM unless it contains \"_mock\": true")

    def all_records(self):
        return list(self.data["records"])

    def create(self, rec):
        ids = [int(r["id"].split("-")[1]) for r in self.data["records"]] or [0]
        new = {"id": f"MOCK-{max(ids) + 1:04d}", **rec}
        self.data["records"].append(new)
        return new["id"]

    def update(self, rec_id, changes):
        for r in self.data["records"]:
            if r["id"] == rec_id:
                r.update(changes)
                return
        raise KeyError(rec_id)

    def save(self, path=None):
        Path(path or self.path).write_text(json.dumps(self.data, indent=2, sort_keys=True), encoding="utf-8")


class LiveCRM(CRMAdapter):
    """Placeholder showing where a real adapter would go. It never connects and never writes."""

    name = "live"

    def __init__(self, *a, **k):
        raise LiveWritesRefused("No live CRM adapter exists in this repository. Dry-run planning against the mock only.")
