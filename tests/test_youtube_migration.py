import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing
from collectors.youtube_migration import migrate

class YoutubeMigrationTest(unittest.TestCase):
    def test_preserve_and_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'content').mkdir()
            (root/'review-content').mkdir()
            (root/'catalog.json').write_text(json.dumps({'channels':[{'id':'c'}]}))
            video={'id':'youtube__abcdefghijk','platform':'youtube','platformId':'abcdefghijk','channelId':'c','groupIds':['g'],'memberIds':['p'],'title':'test'}
            for folder in ('content','review-content'):
                (root/folder/(video['id']+'.json')).write_text(json.dumps(video))
            db=root/'youtube.sqlite'
            report=migrate(root,db)
            self.assertEqual(report['videos'],1)
            self.assertEqual(report['review'],1)
            self.assertEqual(migrate(root,db),report)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(json.loads(conn.execute('SELECT payload FROM videos').fetchone()[0]),video)
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM video_artists').fetchone()[0],2)
