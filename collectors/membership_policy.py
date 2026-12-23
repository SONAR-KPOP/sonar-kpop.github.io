"""Compare observations within one team, retaining the original source records."""
from urllib.parse import unquote


def compare(old, new):
    if old.get("groupId") != new.get("groupId"):
        return "unrelated"
    a, b = old.get("status"), new.get("status")
    if {a, b} == {"last-known", "current"}:
        return "last-lineup"
    same_snapshot = bool(old.get("asOf") and old["asOf"] == new.get("asOf"))
    same_doc = bool(old.get("sourceUrl") and unquote(old["sourceUrl"]) == unquote(new.get("sourceUrl") or ""))
    if same_snapshot and same_doc and not any(
        h.get(k) for h in (old, new) for k in ("startDate", "endDate")
    ):
        return "same-document"
    if {a, b} != {"current", "former"}:
        return "compatible"
    # A snapshot is a point, not an open-ended membership period.
    def period(h):
        start, end = h.get("startDate"), h.get("endDate")
        if start and end:
            return start, end
        return h.get("asOf"), h.get("asOf")
    s, t = period(old)
    u, v = period(new)
    if all((s, t, u, v)):
        return "conflict" if max(s, u) <= min(t, v) else "successive"
    return "undated"


def record_membership(history, new):
    related = [h for h in history if h.get("groupId") == new["groupId"]]
    if new["status"] == "linked" and related:
        return []
    conflicts = [h for h in related if compare(h, new) == "conflict"]
    if conflicts:
        return conflicts
    for h in related:
        if h == new:
            return []
        relation = compare(h, new)
        if relation == "last-lineup" and h["status"] == "last-known":
            return []
        if relation == "same-document":
            if h["status"] in ("linked", "unknown") or new["status"] == "former":
                h.update(new)
            return []
    history.append(new)
    return []


def assess_candidate(member):
    new = member.get("membershipCandidate")
    if not new:
        return None
    history = member.get("membershipHistory", [])
    related = [h for h in history if h["groupId"] == new["groupId"]]
    reasons = {compare(h, new) for h in related}
    for reason in ("conflict", "same-document", "last-lineup", "undated", "successive"):
        if reason in reasons:
            return reason
    return "compatible"


def reconcile_snapshot(member, teams):
    """Retain both observations in the registry. Resolve only the catalog copy."""
    reason = assess_candidate(member)
    if not reason:
        return
    member["membershipAssessment"] = reason
    if reason not in ("same-document", "last-lineup"):
        return
    candidate = member.pop("membershipCandidate")
    if reason != "same-document" or candidate["status"] != "former":
        return
    # A legacy 'current' label also covered unqualified roster listings.
    for old in member["membershipHistory"]:
        if compare(old, candidate) != reason or old["status"] != "current":
            continue
        old.update(candidate)
        roster = teams.get(old["groupId"], {}).get("memberRoster", {})
        for entry in roster.get("entrySources", []):
            if entry.get("memberId") != member["id"] or entry["status"] != "former":
                continue
            name = entry["name"]
            if name in roster["current"]:
                roster["current"].remove(name)
                if name not in roster["former"]:
                    roster["former"].append(name)
