import unittest
from collectors.legal_name_source_audit import profile_extract, source_review
class LegalNameAuditTests(unittest.TestCase):
    def test_labels(self):
        text='<table><tr><th>성명</th><td>김예시</td></tr><tr><th>개명 전 이름</th><td>김기존</td></tr><tr><th>출생</th><td>2000년 1월 1일</td></tr><tr><th>소속 그룹</th><td>Example Team</td></tr></table>\n## 이후\n<table><tr><th>본명</th><td>다른사람</td></tr></table>'
        fields,_=profile_extract(text)
        self.assertEqual([f['value'] for f in fields],['김예시','김기존'])
        row={'birthDate':'2000-01-01'}
        self.assertEqual(source_review(row,'예시',text,['Example Team'],True)['status'],'explicit_name')
        self.assertEqual(source_review(row,'예시',text,['Other Team'],True)['status'],'candidate_identity')
        self.assertEqual(source_review({'birthDate':'2001-01-01'},'예시',text,['Example Team'],True)['status'],'birth_conflict')
    def test_private_and_title_only(self):
        text='<table><tr><th>본명</th><td>비공개</td></tr><tr><th>출생</th><td>2000년 1월 1일</td></tr><tr><th>소속 그룹</th><td>Example Team</td></tr></table>'
        self.assertEqual(source_review({'birthDate':'2000-01-01'},'예시',text,['Example Team'],True)['status'],'explicit_private')
        self.assertEqual(source_review({'birthDate':'2000-01-01'},'예시',text.replace('본명','활동명'),['Example Team'],True)['status'],'no_name_label')
