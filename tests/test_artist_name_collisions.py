import unittest

from collectors.appearance_review import apply_resolution
from collectors.registry import load_config
from collectors.youtube import normalize, prune_stale_attribution, read_overrides


class ArtistNameCollisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config()
        cls.generic = {'id':'test', 'name':'Publisher', 'official':False, 'groupIds':[]}

    def tag(self, title, description=''):
        return normalize({'id':'testTitle01', 'snippet':{'title':title, 'description':description,
                         'publishedAt':'2026-09-10T00:00:00Z', 'channelTitle':'Publisher'}}, self.generic, self.config)

    def test_workdol_cast_only(self):
        result = self.tag('타코 팔랬더니 파티를 열어버림 🌮ㅣ신용산 타코집 알바ㅣ워크돌ㅣ프로미스나인 지원, 채영')
        self.assertEqual(result['groupIds'], ['fromis9'])
        self.assertEqual(set(result['memberIds']), {'person-a3f163a3e0377062','person-3a73f1cd0bfce652'})
        retained = {**result, 'groupIds':['ans','fromis9','gg-99cff0674fce73c6','majors'],
                    'memberIds':['person-4c50c11b539c8ae2','person-06dc3162229035e7',*result['memberIds']]}
        result = prune_stale_attribution(retained,self.generic,self.config)
        self.assertEqual(result['groupIds'], ['fromis9'])
        override = read_overrides()['videos']['85EFhByGD1w']
        corrected = prune_stale_attribution(retained,self.generic,self.config,override)
        self.assertEqual(corrected['groupIds'], ['fromis9'])
        self.assertEqual({row['memberId'] for row in corrected['appearanceEvidence']}, set(corrected['memberIds']))

    def test_ans_j_requires_independent_context(self):
        j = 'person-62f16aafb0b35bca'
        itzy = 'itzy-member-7278cba408bf'
        self.assertNotIn(j,self.tag('J J J J interview')['memberIds'])
        self.assertNotIn(j,self.tag('있지 예지 직캠')['memberIds'])
        self.assertIn(itzy,self.tag('있지 예지 직캠')['memberIds'])
        self.assertIn(j,self.tag('ANS J 직캠')['memberIds'])
        self.assertNotIn(itzy,self.tag('ANS 이예지 직캠')['memberIds'])

    def test_radio_host_is_not_babydontcry_guest(self):
        hyun = 'person-c42b3c594c6d7492'
        result = self.tag('친한친구 이현입니다 | izna | Mhz')
        self.assertNotIn(hyun,result['memberIds'])
        self.assertNotIn('baby-dont-cry',result['groupIds'])
        self.assertNotIn(hyun,self.tag('친한친구 이현입니다 | 베이비돈크라이 출연')['memberIds'])
        self.assertIn(hyun,self.tag('친한친구 이현입니다 | 베이비돈크라이 이현 출연')['memberIds'])

    def test_short_generic_group_names(self):
        for title in ('Kiss the Radio interview','first kiss and S interview','에스 게스트'):
            result = self.tag(title)
            self.assertFalse({'kiss','gg-3ea891caaee2e6ac'}.intersection(result['groupIds']),title)
        for gid,name in [('kiss','KISS'),('gg-3ea891caaee2e6ac','S')]:
            base = self.tag(name)
            verified = apply_resolution(base,self.generic,self.config,
                {'testTitle01:group:'+gid:{'state':'confirmed','evidenceUrl':'https://example.org/cast'}})
            self.assertIn(gid,verified['groupIds'])
