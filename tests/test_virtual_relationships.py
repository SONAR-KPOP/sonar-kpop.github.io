import sqlite3
import unittest
from collectors.virtual_relationships import SCHEMA,link,real_person,virtual_people

class VirtualRelationshipTest(unittest.TestCase):
    def test_separate_ids_and_conflicts(self):
        with sqlite3.connect(':memory:') as db:
            db.execute('CREATE TABLE person_profiles(person_id TEXT)')
            db.executemany('INSERT INTO person_profiles VALUES (?)',[('v1',),('v2',),('p1',),('p2',)])
            db.execute('CREATE TABLE person_kinds(person_id TEXT,kind TEXT)')
            db.executemany('INSERT INTO person_kinds VALUES (?,?)',[('v1','virtual'),('v2','virtual'),('p1','real'),('p2','real')])
            db.executescript(SCHEMA)
            with self.assertRaises(ValueError):link(db,'p2','p1','https://example.com/source')
            link(db,'v1','p1','https://example.com/source')
            link(db,'v2','p1','https://example.com/source')
            self.assertEqual(real_person(db,'v1'),'p1')
            self.assertEqual(virtual_people(db,'p1'),['v1','v2'])
            with self.assertRaises(ValueError):link(db,'v1','p2','https://example.com/source')
            with self.assertRaises(ValueError):link(db,'p1','v1','https://example.com/source')
