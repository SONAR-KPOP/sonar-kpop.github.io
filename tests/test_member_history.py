import unittest
from collectors.member_history import collect, history, normalized, audit
from collectors.registry import load_bundles, load_config


class MemberHistoryTests(unittest.TestCase):
    def test_exact_context_and_conflict(self):
        team = dict(
            id="x",
            name="A.B",
            aliases=[],
            members=[
                dict(
                    id="one",
                    groupId="x",
                    name="한별",
                    birthDate="2000-01-01",
                    aliases=[],
                ),
                dict(id="two", groupId="x", name="별", aliases=[]),
            ],
        )
        rows = [
            ["Han", "Han", "한별", "2001-01-01", "AB", "F", "https://example.org/a"],
            ["Star", "Kim", "별", "1997-01-01", "Other", "M", "https://example.org/b"],
        ]
        matched = collect([team], rows)
        self.assertEqual(set(matched), {"one"})
        self.assertEqual(matched["one"]["status"], "conflict")
        self.assertEqual(team["members"][0]["birthDate"], "2000-01-01")
        self.assertFalse(
            collect([team], rows + [rows[0][:3] + ["1990-01-01"] + rows[0][4:]])
        )

    def test_events_and_provenance(self):
        cfg = load_config()
        m = {x["id"]: x for x in cfg["members"]}
        self.assertEqual(m["ive-yujin"]["birthDate"], "2003-09-01")
        self.assertEqual(m["ive-wonyoung"]["birthDate"], "2004-08-31")
        self.assertEqual(
            {e["date"] for e in m["ive-yujin"]["debutHistory"]},
            {"2018-10-29", "2021-12-01"},
        )
        self.assertIn("박지수", m["tw-jihyo"]["formerLegalNames"])
        self.assertIn("카쥬", m["izone-kwon-eun-bi"]["formerStageNames"])
        self.assertTrue(all(e.get("sourceUrl") for e in m["tw-jihyo"]["debutHistory"]))
        self.assertEqual(
            [
                x["date"]
                for x in m["tw-nayeon"]["debutHistory"]
                if x.get("groupId") == "twice"
            ],
            ["2015-10-20"],
        )

    def test_audit_complete_and_no_inferred_personal_facts(self):
        b = load_bundles()[0]
        result = audit(b)
        self.assertEqual(len(result["members"]), sum(len(x["members"]) for x in b))
        self.assertEqual(
            len(result["members"]), len({r["id"] for r in result["members"]})
        )
        for r in result["members"]:
            if r["gender"]:
                self.assertTrue(r["genderSource"])
            for item in r["debutHistory"]:
                self.assertNotEqual(item["kind"], "group-date-inferred")

    def test_unknown_is_not_legal_name(self):
        self.assertFalse(history({"legalNames": {"und": "불명"}}))
        self.assertEqual(
            [x["value"] for x in history({"legalNames": {"und": "가 → 나"}})],
            ["가", "나"],
        )

    def test_reviewed_dates_and_candidate_only_sources(self):
        from collectors.namuwiki_register import merge_fact
        from collectors.profile_trust import candidate_only

        self.assertTrue(candidate_only("https://www.dbkpop.com/db/"))
        self.assertFalse(candidate_only("https://dbkpop.com.example.org/"))
        record = {}
        src = {"sourceUrl": "https://dbkpop.com/db/"}
        self.assertEqual(merge_fact(record, "gender", "f", src, "official_verified"), "candidate_only")
        self.assertNotIn("gender", record)
        rows = audit(load_bundles()[0])["members"]
        expected = {"설아": "1994-12-26", "수빈": "1996-07-14",
                    "루다": "1997-02-06", "다원": "1997-05-27"}
        checked = set()
        for row in rows:
            if row["genderCandidate"] and row["gender"]:
                self.assertEqual(row["genderSource"]["sourceType"], "group-category")
            if row["groupId"] != "wjsn" or row["name"] not in expected:
                continue
            checked.add(row["name"])
            self.assertEqual(row["birthDate"], expected[row["name"]])
            self.assertNotIn("birth-conflict", row["flags"])
            self.assertNotIn("published-date-difference", row["flags"])
            target = dict(birthDate=row["birthDate"], profileSources={"birthDate":row["birthSource"]})
            for date, status in [(row["directoryObservation"]["date"], "reviewed_alternate"),
                                 ("2000-01-01", "conflict_detected")]:
                self.assertEqual(merge_fact(target, "birthDate", date,
                                 {"sourceUrl":"https://example.org/"}, "official_verified"), status)
                self.assertEqual(target["birthDate"], row["birthDate"])
        self.assertEqual(checked, set(expected))
        self.assertTrue(any(r["genderCandidate"] for r in rows))

    def test_same_day_solo_and_reviewed_names(self):
        from collectors.member_history import extend
        bundles = load_bundles()[0]
        groups = {g['id']:g for g in bundles}
        self.assertEqual(groups['dalsooobin']['soloDebutDate'], '2016-05-12')
        same_day = groups['dal-shabet']['debutDate']
        groups['dalsooobin']['soloDebutDate'] = same_day
        extend(bundles)
        members = {m['id']:m for g in bundles for m in g['members']}
        self.assertIn(same_day, [h['date'] for h in members['dal-shabet-dalsooobin']['debutHistory'] if h['kind']=='solo'])
        self.assertEqual(members['clc-ye-eun']['name'],'예은')
        self.assertTrue({'다니엘 준 마쉬','다니엘 마쉬','모지혜','마쉬다니엘'} <=
                        {h['value'] for h in members['nj-danielle']['legalNameHistory']})
        self.assertEqual(members['weeekly-member-0a2f9dd400ad']['membershipAssessment'],'last-lineup')

    def test_mixed_and_explicit_gender_evidence(self):
        from collectors.gender_evidence import apply_gender
        from pathlib import Path
        import tempfile, json
        group = dict(id='g', name='Team', aliases=['Team'], gender='mixed', members=[
            dict(id='a', groupId='g', name='A', aliases=[]),
            dict(id='b', groupId='g', name='B', aliases=[]),
            dict(id='c', groupId='g', name='C', aliases=[])])
        with tempfile.TemporaryDirectory() as tmp:
            entry = dict(url='https://www.melon.com/artist/detail.htm?artistId=123',
                         title='Team', kind='혼성', rows=[['A (Team)', 'f'], ['B', 'm']])
            Path(tmp,'gender-evidence.json').write_text(json.dumps(dict(checkedAt='2026-12-20', groups={'g':entry})))
            apply_gender([group],tmp)
        self.assertEqual([m.get('gender') for m in group['members']],['f','m',None])
        from collectors.register_new_ids import register
        from collectors.sonar_ids import RegistryIds
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp,'ids.sqlite')
            self.assertEqual(register([group],path),{'f':1,'m':1,'u':1,'gc':1})
            self.assertEqual(register([group],path),{})
            self.assertTrue(RegistryIds(path).lookup('artist','g').sonar_id.startswith('gc'))

    def test_reconcile_cross_group_keeps_owner_and_reports_change(self):
        from collectors.member_roster import reconcile
        member = dict(id='p', groupId='a', name='Name', aliases=['Name'],
                      membershipHistory=[dict(groupId='b',status='linked')])
        groups = [dict(id='a', members=[member]),dict(id='b', members=[],
                  memberRoster=dict(linked=['Name'],evidenceUrl='https://example.com',checkedAt='2026-12-20'))]
        result, report = reconcile(groups)
        self.assertEqual(report['added'], [])
        self.assertEqual(report['changedGroupIds'], ['a'])
        self.assertEqual(len(result[0]['members']),1)
        self.assertEqual(len(result[1]['members']),0)

class AffiliationGenderTests(unittest.TestCase):
    def test_inference_and_exceptions(self):
        from collectors.gender_evidence import apply_affiliation_gender
        a=dict(id="a",groupId="g")
        b=dict(id="b",groupId="g",gender="m",profileSources={"gender":{"sourceType":"official"}})
        c=dict(id="c",groupId="mix")
        d=dict(id="d",groupId="g",membershipHistory=[dict(groupId="boy",status="former",sourceUrl="https://example.org")])
        e=dict(id="e",groupId="g",genderReview=[{"value":"m"}])
        groups=[dict(id="g",gender="girl",members=[a,b,d,e]),dict(id="mix",gender="mixed",members=[c]),
                dict(id="boy",gender="boy",members=[]),dict(id="solo",artistType="solo",gender="girl",members=[])]
        apply_affiliation_gender(groups)
        self.assertEqual(a["gender"],"f")
        self.assertEqual(a["profileSources"]["gender"]["sourceType"],"group-category")
        self.assertEqual(b["gender"],"m")
        self.assertIn("affiliationGenderReview",b)
        for row in (c,d,e):self.assertNotIn("gender",row)
        self.assertEqual(groups[-1]["personProfile"]["gender"],"f")
        apply_affiliation_gender(groups)
        self.assertEqual(a["gender"],"f")
