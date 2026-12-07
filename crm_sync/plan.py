"""Build a dry-run plan. This module never writes anything."""

POLICIES = ("crm_wins", "incoming_wins", "newest_wins", "manual_review")


def _norm(field, v):
    v = (v or "").strip()
    return v.lower() if field in ("email", "domain") else v


def build_plan(incoming, crm_records, mapping, policy="manual_review"):
    """incoming: list of dicts with the source column names.

    mapping: {"match_on": [...], "fields": {incoming_col: crm_field}, "never_overwrite": [...],
              "required_for_create": [...], "updated_col": "enriched_on"}
    Returns a list of action dicts: create / update / skip / conflict / reject.
    """
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {POLICIES}")
    fmap = mapping["fields"]
    inv = {}
    for k in mapping["match_on"]:
        inv[k] = {}
        for r in crm_records:
            v = _norm(k, r.get(k))
            if v:
                inv[k].setdefault(v, []).append(r)
    plan, seen = [], set()
    for i, src in enumerate(incoming, start=1):
        mapped = {crm: (src.get(col) or "").strip() for col, crm in fmap.items()}
        mapped = {k: v for k, v in mapped.items() if v != ""}
        keys = tuple(_norm(k, mapped.get(k)) for k in mapping["match_on"])
        base = {"row": i, "identity": mapped.get(mapping["match_on"][0]) or mapped.get("domain") or "(none)"}
        if not any(keys):
            plan.append({**base, "action": "reject", "reason": "no match key present", "changes": {}})
            continue
        if keys in seen:
            plan.append({**base, "action": "skip", "reason": "duplicate of an earlier incoming row", "changes": {}})
            continue
        seen.add(keys)
        hits = {}
        for k, v in zip(mapping["match_on"], keys):
            for r in inv[k].get(v, []) if v else []:
                hits[r["id"]] = r
        if len(hits) > 1:
            plan.append({**base, "action": "conflict", "reason": "matches several CRM records: " + ", ".join(sorted(hits)),
                         "changes": {}})
            continue
        if not hits:
            missing = [f for f in mapping.get("required_for_create", []) if f not in mapped]
            if missing:
                plan.append({**base, "action": "reject", "reason": "missing required fields for create: " + ", ".join(missing),
                             "changes": {}})
            else:
                plan.append({**base, "action": "create", "reason": "no CRM match", "changes": mapped})
            continue
        rec = next(iter(hits.values()))
        changes, conflicts = {}, {}
        for f, new in mapped.items():
            old = (rec.get(f) or "")
            if _norm(f, old) == _norm(f, new):
                continue
            if f in mapping.get("never_overwrite", []) and old:
                conflicts[f] = {"crm": old, "incoming": new, "why": "field is protected"}
            elif old == "":
                changes[f] = new  # filling a blank is always safe
            elif policy == "incoming_wins":
                changes[f] = new
            elif policy == "crm_wins":
                pass
            elif policy == "newest_wins":
                col = mapping.get("updated_col", "enriched_on")
                inc_d, crm_d = src.get(col, ""), rec.get("updated_on", "")
                if not inc_d or not crm_d:
                    conflicts[f] = {"crm": old, "incoming": new, "why": "a date needed for newest_wins is missing"}
                elif inc_d > crm_d:
                    changes[f] = new
            else:
                conflicts[f] = {"crm": old, "incoming": new, "why": "values differ; policy is manual_review"}
        if conflicts:
            plan.append({**base, "action": "conflict", "crm_id": rec["id"], "reason": "field conflicts need a person",
                         "changes": changes, "conflicts": conflicts})
        elif changes:
            plan.append({**base, "action": "update", "crm_id": rec["id"], "reason": "fills blanks / allowed overwrites",
                         "changes": changes})
        else:
            plan.append({**base, "action": "skip", "crm_id": rec["id"], "reason": "already up to date", "changes": {}})
    return plan


def summarize(plan):
    s = {k: 0 for k in ("create", "update", "skip", "conflict", "reject")}
    for p in plan:
        s[p["action"]] += 1
    return s


def apply_to_mock(plan, adapter):
    """Apply create/update actions to a MockCRM only. Conflicts, skips and rejects are never applied."""
    if not getattr(adapter, "writes_allowed", False) or adapter.name != "mock":
        raise PermissionError("writes are only allowed on the mock adapter")
    done = []
    for p in plan:
        if p["action"] == "create":
            done.append(("create", adapter.create(dict(p["changes"]))))
        elif p["action"] == "update":
            adapter.update(p["crm_id"], p["changes"])
            done.append(("update", p["crm_id"]))
    return done
