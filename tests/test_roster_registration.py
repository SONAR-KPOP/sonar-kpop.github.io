"""Verify sourced roster registration and stable SQLite replay."""
import json
import tempfile
import unittest
from pathlib import Path

from collectors.registry import CONFIG, load_bundles, load_config
from collectors.migrate_ids import migrate, SEED
from collectors.register_new_ids import replay_extension, register
from collectors.sonar_ids import RegistryIds
from collectors.reviewed_people import apply_review


class RegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reports = [json.loads(p.read_text(encoding="utf8"))
                       for p in sorted((CONFIG.parent / "reports").glob("roster-registration-batch-*.json"))]
        cls.bundles = load_bundles()[0]

    def test_stable_sqlite_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ids.sqlite"
            migrate(self.bundles, path, SEED)
            # Reference-only identities reserve the first post-bootstrap numbers.
            apply_review(path)
            extension = CONFIG / "sonar-ids-mixed.tsv"
            replay_extension(path, extension)
            replay_extension(path, extension)
            ids = RegistryIds(path)
            for report in self.reports:
                for row in report["newIds"]:
                    identity = ids.lookup("member", row["id"])
                    self.assertIsNotNone(identity, row["id"])
                    self.assertEqual((identity.sonar_id, identity.uid), (row["sonarId"], row["uuid"]))
            self.assertEqual(register(self.bundles, path), {})

    def test_membership_projection(self):
        catalog = load_config()
        members = {m["id"]: m for m in catalog["members"]}
        for report in self.reports:
            for group in report["groups"]:
                for row in group["existingLinks"]:
                    self.assertIn(row["id"], members)
                    self.assertTrue(any(h["groupId"] == group["groupId"]
                                        for h in members[row["id"]].get("membershipHistory", [])),
                                    (group["groupId"], row["id"]))
                for row in group["newMembers"]:
                    self.assertIn(row["id"], members)
                    self.assertEqual(members[row["id"]]["groupId"], group["groupId"])
