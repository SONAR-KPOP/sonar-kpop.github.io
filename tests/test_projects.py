import sqlite3
import unittest
from collectors.projects import SCHEMA,seed_projects,register_participant,participants

class ProjectTest(unittest.TestCase):
    def test_project_and_group_separate(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('CREATE TABLE person_profiles(person_id TEXT)')
            db.execute("INSERT INTO person_profiles VALUES ('v1')")
            db.executescript(SCHEMA)
            seed_projects(db)
            seed_projects(db)
            register_participant(db,'project-girls-reverse','v1','debuted','reviewed source')
            register_participant(db,'project-girls-reverse','v1','debuted','reviewed source')
            self.assertEqual(len(participants(db,'project-girls-reverse')),1)
            self.assertEqual(db.execute('SELECT group_id FROM project_groups').fetchone(),('feverse',))
            with self.assertRaises(ValueError):register_participant(db,'project-girls-reverse','missing','unknown','source')
