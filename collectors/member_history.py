"""Offline, field-sourced member history and review queue. No network access."""

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from .gender_evidence import apply_gender, apply_affiliation_gender
from .membership_policy import reconcile_snapshot, record_membership
from .profile_trust import candidate_only
from .registry import CONFIG, load_bundles
from .reviewed_people import annotate, policy


def normalized(value):
    return re.sub(
        "[^가-힣a-z0-9]", "", unicodedata.normalize("NFKC", value or "").casefold()
    )


def names(record):
    return {
        normalized(k)
        for k in [
            record["name"],
            record.get("nameEn"),
            record.get("nameKo"),
            *record.get("aliases", []),
        ]
        if normalized(k)
    }


def collect(bundles, observations):
    """Join a normalized directory export by group and name. Keep competing rows out."""
    index = defaultdict(set)
    for stage, full, ko, dob, group, gender, url in observations:
        if (
            gender not in ("M", "F")
            or not url.startswith("https://")
            or not normalized(group)
        ):
            continue
        date.fromisoformat(dob)
        for name in {normalized(stage), normalized(ko), normalized(full)} - {""}:
            index[normalized(group), name].add(
                (dob, gender.lower(), stage, full, group, url)
            )
    by_id = {g["id"]: names(g) for g in bundles}
    results = {}
    for g in bundles:
        for m in g["members"]:
            gids = {g["id"]} | {h["groupId"] for h in m.get("membershipHistory", [])}
            candidates = {
                row
                for gid in gids
                for alias in by_id.get(gid, ())
                for name in names(m)
                for row in index.get((alias, name), ())
            }
            if len(candidates) != 1:
                continue
            dob, gender, stage, full, group, url = candidates.pop()
            status = (
                "candidate"
                if not m.get("birthDate")
                else ("agree" if dob == m["birthDate"] else "conflict")
            )
            results[m["id"]] = dict(
                date=dob,
                gender=gender,
                stage=stage,
                fullName=full,
                group=group,
                status=status,
                candidateOnly=candidate_only(url),
                sourceUrl=url,
            )
    return results


def history(member):
    raw = member.get("legalNames") or {}
    if isinstance(raw, list):
        raw = {i: v for i, v in enumerate(raw)}
    result = []
    # Object key order is not semantic; SQLite canonical JSON sorts keys.
    def language_order(item):
        lang, value = item
        code = (value.get("lang") or value.get("language") or "und") if isinstance(lang, int) and isinstance(value, dict) else lang
        korean = str(code).lower().replace("_", "-").split("-")[0] in ("ko", "kor", "kr", "한국어")
        return (not korean, lang)
    for lang, v in sorted(raw.items(), key=language_order):
        value = v.get("text") or v.get("name") if isinstance(v, dict) else v
        if isinstance(lang, int):
            lang = (
                (v.get("lang") or v.get("language")) if isinstance(v, dict) else "und"
            )
        for pos, name in enumerate((value or "").split("→")):
            if name.strip() not in (
                "",
                "불명",
                "미상",
                "비공개",
                "unknown",
                "-",
                "미공개",
            ):
                result.append(
                    dict(
                        value=name.strip(),
                        language=lang,
                        status="former" if pos < value.count("→") else "recorded",
                        **member.get("profileSources", {}).get("legalNames", {})
                    )
                )
    return result


def evidence(url, kind, checked):
    return dict(
        sourceUrl=url,
        sourceType=kind,
        checkedAt=checked,
        verificationStatus="public_source",
    )


def extend(bundles, config=CONFIG):
    data = json.loads(
        (Path(config) / "member-evidence.json").read_text(encoding="utf8")
    )
    checked = data["checkedAt"]
    teams = {g["id"]: g for g in bundles}
    members = {x["id"]: x for g in bundles for x in g["members"]}
    # Reuse canonical member IDs for independently reviewed roster affiliations.
    for g in bundles:
        for entry in (g.get('memberRoster') or {}).get('entrySources', []):
            m = members.get(entry.get('memberId'))
            if not m or entry.get('status') != 'linked' or entry.get('verificationStatus') != 'public_source' or not entry.get('sourceUrl', '').startswith('https://'):
                continue
            record_membership(m.setdefault('membershipHistory', []), dict(groupId=g['id'], status='linked', sourceUrl=entry['sourceUrl'], sourceCheckedAt=entry.get('checkedAt'), startDate=None, endDate=None, verificationStatus='public_source'))
    lookup = lambda x: x.get("reviewedMemberId", x["id"])
    linked = defaultdict(list)
    for m in members.values():
        linked[lookup(m)].append(m)
    for gid, obs in data["groupDates"].items():
        if gid not in teams:
            continue
        g = teams[gid]
        if g.get("debutDate") == obs["previous"]:
            g["debutDate"] = obs["date"]
            g.setdefault("profileSources", {})["debutDate"] = evidence(
                obs["url"], "official", checked
            )
    for mid, m in members.items():
        reconcile_snapshot(m, teams)
        sources = m.setdefault("profileSources", {})
        obs = data["directory"].get(mid)
        if obs and (obs[7] != m["groupId"] or obs[6] not in [m["name"], *m.get("aliases", [])]):
            obs = None
        if obs:
            dob, gender, stage, full, group, url = obs[:6]
            source = evidence(url, "directory", checked)
            if candidate_only(url):
                source.update(verificationStatus="candidate_only", confidence="low")
            m["directoryObservation"] = dict(
                date=dob, gender=gender, stageName=stage, fullName=full, group=group, **source
            )
        extra = data["profiles"].get(mid, {})
        if "publishedBirthDate" in extra:
            m["publishedBirthDate"], url = extra["publishedBirthDate"]
            sources["publishedBirthDate"] = evidence(url, "official", checked)
        if "birthDate" in extra:
            value, url, kind = extra["birthDate"]
            date.fromisoformat(value)
            if not candidate_only(url) and not sources.get("birthDate", {}).get("locked") and (not m.get("birthDate") or m["birthDate"] == value):
                m.update(birthDate=value, birthDatePrecision="day")
                sources["birthDate"] = sources["birthDatePrecision"] = evidence(
                    url, kind, checked
                )
        if obs and not candidate_only(obs[5]) and not m.get("gender") and obs[0] == m.get("birthDate"):
            m["gender"] = obs[1]
            sources["gender"] = source
        m["legalNameHistory"] = history(m) + m.get("legalNameHistory", [])
        stage_src = sources.get("name", {})
        if not stage_src:
            stage_src = next(
                (
                    dict(
                        sourceUrl=h.get("sourceUrl"),
                        checkedAt=h.get("sourceCheckedAt"),
                        sourceType="roster",
                    )
                    for h in m.get("membershipHistory", [])
                    if h["groupId"] == m["groupId"] and h.get("sourceUrl")
                ),
                {},
            )
        m["stageNameHistory"] = [
            dict(value=m["name"], groupId=m["groupId"], status="recorded", **stage_src)
        ] + m.get("stageNameHistory", [])
        for field in ["legalNameHistory", "stageNameHistory"]:
            for value, status, url in extra.get(field, []):
                m[field].append(
                    dict(
                        value=value,
                        status=status,
                        **evidence(url, "reviewed-profile", checked)
                    )
                )
        m.setdefault("debutHistory", [])
        for kind, when, gid, url in extra.get("events", []):
            precision = "month" if len(when) == 7 else "day"
            date.fromisoformat(when + "-01" if precision == "month" else when)
            m["debutHistory"].append(
                dict(
                    kind=kind,
                    date=when,
                    precision=precision,
                    groupId=gid,
                    groupName=teams[gid]["name"],
                    **evidence(url, "career", checked)
                )
            )
        m["priorGroups"] = m.get("priorGroups", []) + extra.get("priorGroups", [])
        for h in m.get("membershipHistory", []):
            gid = h["groupId"]
            if h.get("status") == "former" and gid in teams and h.get("sourceUrl"):
                m["priorGroups"].append(
                    dict(
                        h,
                        name=teams[gid]["name"],
                        checkedAt=h.get("sourceCheckedAt"),
                        sourceType="roster",
                    )
                )
    for solo in bundles:
        if solo.get("artistType") != "solo":
            continue
        ids = solo.get("relatedMemberIds", [])
        mid = solo.get("reviewedMemberId") or (ids[0] if len(ids) == 1 else None)
        if mid not in members:
            continue
        target = members[mid]
        src = solo.get("profileSources", {}).get("soloDebutDate", {})
        if solo.get("soloDebutDate") and src.get("sourceUrl"):
            target["debutHistory"].append(
                dict(
                    kind="solo", date=solo["soloDebutDate"], artistId=solo["id"], **src
                )
            )
    apply_gender(bundles, config)
    for family in linked.values():
        for field in (
            "legalNameHistory",
            "stageNameHistory",
            "debutHistory",
            "priorGroups",
        ):
            values = []
            for m in family:
                for v in m[field]:
                    if v not in values:
                        values.append(v)
            if field == "debutHistory":
                values.sort(key=lambda v: v["date"])
            for m in family:
                m[field] = values
        for m in family:
            m["formerLegalNames"] = list(
                dict.fromkeys(
                    h["value"] for h in m["legalNameHistory"] if h["status"] == "former"
                )
            )
            m["formerStageNames"] = list(
                dict.fromkeys(
                    h["value"] for h in m["stageNameHistory"] if h["status"] == "former"
                )
            )
            for field in ("birthDate", "gender"):
                known = {x[field]: x for x in family if x.get(field)}
                if len(known) == 1 and not m.get(field):
                    value, x = next(iter(known.items()))
                    src = x["profileSources"].get(field)
                    if not src:
                        continue
                    m[field] = value
                    m["profileSources"][field] = dict(src, linkedFrom=x["id"])
                    if field == "birthDate":
                        m["birthDatePrecision"] = x["birthDatePrecision"]

        # Candidate values may follow an approved identity link, never become facts.
        for m in family:
            matches = {}
            for x in family:
                obs = x.get("directoryObservation")
                if (obs and obs.get("confidence") == "low"
                        and obs["date"] == m.get("birthDate") == x.get("birthDate")):
                    matches[obs["gender"]] = (obs, x["id"])
            if not m.get("gender") and len(matches) == 1:
                value, (obs, origin) = next(iter(matches.items()))
                m["genderCandidate"] = dict(
                    value=value, sourceUrl=obs["sourceUrl"], sourceType="directory",
                    checkedAt=obs["checkedAt"], confidence="low",
                    verificationStatus="candidate_only", sourceMemberId=origin,
                )

    apply_affiliation_gender(bundles)


def audit(bundles, config=CONFIG):
    from copy import deepcopy

    bundles = deepcopy(bundles)
    annotate(bundles, policy(config))
    extend(bundles, config)
    teams = {g["id"]: g for g in bundles}
    rows = []
    source_keys = defaultdict(set)
    for g in bundles:
        for m in g["members"]:
            key = m.get("reviewedMemberId", m["id"])
            url = m.get("profileSources", {}).get("birthDate", {}).get("sourceUrl")
            if url:
                source_keys[unquote(url)].add(key)
    counts = Counter()
    for g in bundles:
        for m in g["members"]:
            flags = []
            sources = m.get("profileSources", {})
            dob = m.get("birthDate")
            src = sources.get("birthDate", {})
            url = src.get("sourceUrl", "")
            obs = m.get("directoryObservation")
            if not dob:
                flags.append("missing-birth")
            elif not url.startswith("https://") or not src.get("checkedAt"):
                flags.append("birth-source")
            if url and len(source_keys[unquote(url)]) > 1:
                counts["sharedBirthSource"] += 1
            reviewed = src.get("reviewedAlternate") if (
                src.get("locked") and src.get("verificationStatus") == "manual_reviewed"
                and dob == src.get("reviewedValue")
            ) else None
            if m.get("genderCandidate"):
                counts["lowConfidenceGenderCandidates"] += 1
            if m.get("publishedBirthDate") and dob != m["publishedBirthDate"] and m["publishedBirthDate"] != reviewed:
                flags.append("published-date-difference")
            if len({h["value"] for h in m["legalNameHistory"]}) > 1:
                counts["multipleLegalNames"] += 1
            if obs and dob:
                if obs["date"] != dob:
                    if obs["date"] == reviewed:
                        counts["reviewedBirthAlternates"] += 1
                    elif candidate_only(obs["sourceUrl"]):
                        counts["lowConfidenceBirthDifferences"] += 1
                    else:
                        flags.append("birth-conflict")
                else:
                    counts["directoryDateMatches"] += 1
            if "namu.wiki/w/" in url:
                title = unquote(url.split("/w/", 1)[1]).split("(")[0]
                labels = names(m) | {
                    normalized(n["value"].split("(")[0])
                    for n in m["legalNameHistory"] + m["stageNameHistory"]
                }
                if normalized(title) not in labels:
                    flags.append("source-title-review")
            if m.get("genderReview"):
                flags.append("gender-conflict")
            if not m.get("gender"):
                flags.append("missing-gender")
            if not m["legalNameHistory"]:
                flags.append("missing-legal")
            if not m["debutHistory"]:
                flags.append("missing-debut")
            for event in m["debutHistory"]:
                if dob and dob > event["date"]:
                    flags.append("date-order")
            memberships = []
            for h in m.get("membershipHistory", []):
                if h["groupId"] not in teams:
                    flags.append("unknown-group")
                if (
                    h.get("startDate")
                    and h.get("endDate")
                    and h["startDate"] > h["endDate"]
                ):
                    flags.append("membership-order")
                if not h.get("sourceUrl") or not h.get("sourceCheckedAt"):
                    flags.append("membership-source")
                memberships.append(h)
            if not memberships:
                flags.append("missing-membership-source")
            reason = m.get("membershipAssessment")
            if reason:
                counts["membership-" + reason] += 1
            if reason == "conflict":
                flags.append("membership-conflict")
            elif reason == "undated":
                flags.append("membership-date-review")
            for field in (
                "birthDate",
                "gender",
                "legalNameHistory",
                "debutHistory",
                "formerLegalNames",
                "formerStageNames",
                "priorGroups",
            ):
                if m.get(field):
                    counts[field] += 1
            if len(m["debutHistory"]) > 1:
                counts["multipleDebuts"] += 1
            row = {
                k: m.get(k)
                for k in [
                    "id",
                    "name",
                    "groupId",
                    "gender",
                    "birthDate",
                    "birthDatePrecision",
                    "legalNameHistory",
                    "stageNameHistory",
                    "formerLegalNames",
                    "formerStageNames",
                    "debutHistory",
                    "priorGroups",
                    "directoryObservation",
                    "genderCandidate",
                    "genderReview",
                    "publishedBirthDate",
                    "membershipAssessment",
                ]
            }
            rows.append(
                dict(
                    row,
                    group=g["name"],
                    personKey=m.get("reviewedMemberId", m["id"]),
                    publishedSource=sources.get("publishedBirthDate"),
                    groupDebut=g.get("debutDate"),
                    birthSource=src,
                    genderSource=sources.get("gender"),
                    memberships=memberships,
                    flags=sorted(set(flags)),
                )
            )
    return dict(
        records=len(rows),
        people=len({r["personKey"] for r in rows}),
        counts=dict(counts),
        flags=dict(Counter(f for r in rows for f in r["flags"])),
        members=rows,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("work/member-history.json"))
    args = parser.parse_args()
    result = audit(load_bundles()[0])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    print({k: v for k, v in result.items() if k != "members"})
