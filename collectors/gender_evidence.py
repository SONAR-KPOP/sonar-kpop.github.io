"""Match explicit individual gender observations from credited music profiles."""
import json
from collections import defaultdict
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit


def norm(value):
    return re.sub(r"[^a-z0-9가-힣]", "", unicodedata.normalize("NFKC", value or "").casefold())


def labels(value):
    return {norm(value), *(norm(x) for x in re.split(r"[()]", value))} - {""}


def apply_gender(bundles, config):
    path = Path(config) / "gender-evidence.json"
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf8"))
    members = {m["id"]: m for g in bundles for m in g["members"]}
    index = defaultdict(lambda: defaultdict(set))
    for m in members.values():
        gids = {m["groupId"]} | {h["groupId"] for h in m.get("membershipHistory", [])}
        aliases = {norm(x) for x in [m["name"], *m.get("aliases", []), m.get("nameEn"), m.get("nameKo")] if x}
        for gid in gids:
            for alias in aliases:
                index[gid][alias].add(m["id"])
    observed = {}
    for g in bundles:
        entry = data["groups"].get(g["id"])
        if not entry or urlsplit(entry["url"]).hostname != "www.melon.com":
            continue
        team_names = {norm(x) for x in [g["name"], *g["aliases"]]}
        if not labels(entry["title"]) & team_names:
            continue
        if entry.get("kind") not in ({"혼성"} if g["gender"] == "mixed" else {"여성"} if g["gender"] == "girl" else {"남성"}):
            continue
        for name, gender in entry["rows"]:
            if gender not in ("f", "m"):
                continue
            aliases = labels(name) - team_names
            candidates = set().union(*(index[g["id"]].get(alias, set()) for alias in aliases))
            if len(candidates) != 1:
                continue
            m = members[next(iter(candidates))]
            observed.setdefault(m["id"], []).append(dict(
                value=gender, sourceUrl=entry["url"], sourceType="music-profile",
                checkedAt=data["checkedAt"], verificationStatus="public_source",
                sourceGroupId=g["id"], sourceName=name))
    groups = {g["id"]: g for g in bundles}
    for mid, row in data.get("individuals", {}).items():
        m = members.get(mid)
        if not m or urlsplit(row["url"]).hostname != "www.melon.com" or row["birth"] != m.get("birthDate"):
            continue
        names = {norm(x) for x in [m["name"], *m.get("aliases", [])]}
        g = groups[m["groupId"]]
        names_of_team = {norm(x) for x in [g["name"], *g["aliases"]]}
        affiliation = set().union(*(labels(x) for x in re.split(r"[,/]", row["aff"])))
        if not (labels(row["title"]) & names and affiliation & names_of_team):
            continue
        gender = {"여성": "f", "남성": "m"}.get(row["type"])
        if gender:
            observed.setdefault(mid, []).append(dict(
                value=gender, sourceUrl=row["url"], sourceType="music-profile",
                checkedAt=data["checkedAt"], verificationStatus="public_source",
                sourceGroupId=g["id"], sourceName=row["title"]))
    for mid, rows in observed.items():
        m = members[mid]
        values = {row["value"] for row in rows}
        if len(values) != 1 or (m.get("gender") and m["gender"] not in values):
            m["genderReview"] = rows
            continue
        if not m.get("gender"):
            m["gender"] = rows[0]["value"]
            m.setdefault("profileSources", {})["gender"] = rows[0]
        m["genderEvidence"] = rows


def apply_affiliation_gender(bundles):
    """Use registered single-gender career context only after individual evidence.
    Mixed teams and ambiguous or conflicting affiliations never supply a value.
    """
    teams = {g["id"]: g for g in bundles}
    category = {"girl": "f", "boy": "m"}
    canonical = {"f": "f", "female": "f", "여성": "f", "m": "m", "male": "m", "남성": "m"}
    affiliations = defaultdict(set)
    families = defaultdict(list)
    for g in bundles:
        for m in g.get("members", []):
            key = m.get("reviewedMemberId") or m["id"]
            families[key].append(m)
            if m.get("groupId") == g["id"]:
                affiliations[key].add(g["id"])
            for h in m.get("membershipHistory", []):
                if (h.get("status") in ("current", "former") and h.get("sourceUrl")
                        and h.get("verificationStatus") != "candidate_only"):
                    affiliations[key].add(h.get("groupId"))
        if g.get("artistType") == "solo":
            p = g.setdefault("personProfile", {})
            # Solo identity is its own registered artist, not a name-based link.
            key = ("solo", g["id"])
            families[key].append(p)
            affiliations[key].add(g["id"])
    for key, family in families.items():
        gids = sorted(gid for gid in affiliations[key] if gid in teams and teams[gid].get("gender") in category)
        inferred = {category[teams[gid]["gender"]] for gid in gids}
        direct = {canonical[m["gender"]] for m in family if m.get("gender") in canonical
                  and m.get("profileSources", {}).get("gender", {}).get("sourceType") != "group-category"}
        for m in family:
            # Recompute previously inferred values rather than treating them as direct.
            src = m.get("profileSources", {}).get("gender", {})
            if src.get("sourceType") == "group-category":
                m.pop("gender", None)
                m["profileSources"].pop("gender", None)
            if m.get("gender") in canonical:
                if inferred and inferred != {canonical[m["gender"]]}:
                    m["affiliationGenderReview"] = {"reason": "individual-category-conflict", "sourceGroupIds": gids}
                continue
            if m.get("genderReview") or len(direct) > 1 or m.get("genderStatus") in ("private", "not_applicable"):
                continue
            if len(inferred) != 1 or (direct and direct != inferred):
                if inferred:
                    m["affiliationGenderReview"] = {"reason": "conflicting-affiliations", "sourceGroupIds": gids}
                continue
            value = next(iter(inferred))
            sources = []
            for gid in gids:
                team = teams[gid]
                roster = team.get("memberRoster") or {}
                if roster.get("evidenceUrl"):
                    sources.append(roster["evidenceUrl"])
                gs = team.get("profileSources", {}).get("gender", {})
                if gs.get("sourceUrl"):
                    sources.append(gs["sourceUrl"])
            evidence = dict(value=value, sourceType="group-category",
                            verificationStatus="inferred_from_affiliation", sourceGroupIds=gids,
                            sourceUrls=list(dict.fromkeys(sources)), checkedAt="2026-12-21")
            if sources:
                evidence["sourceUrl"] = sources[0]
            m["gender"] = value
            m.setdefault("profileSources", {})["gender"] = evidence
