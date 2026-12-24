import tempfile,sqlite3,unittest
from pathlib import Path
from collectors.wiki_dump import DumpClient,inspect

class DumpTests(unittest.TestCase):
    def test_exact_title(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'dump.sqlite'
            with sqlite3.connect(p) as c:
                c.execute('CREATE TABLE docs(title TEXT PRIMARY KEY,body TEXT)')
                c.execute('INSERT INTO docs VALUES (?,?)',('아이돌','본문'))
            self.assertTrue(inspect(p))
            client=DumpClient(p,'docs','title','body')
            try:
                self.assertEqual(client.article('아이돌')['text'],'본문')
                self.assertFalse(client.article('없는 문서')['found'])
            finally:client.close()
