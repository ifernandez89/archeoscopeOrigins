import os
import unittest
from unittest.mock import patch

import psycopg2

from backend import credentials_manager
from backend.credentials_manager import CredentialsManager


class CredentialsManagerOfflineTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "",
                "CREDENTIALS_MASTER_KEY": "test-only-key",
                "ENV": "test",
            },
        )
        self.environment.start()

    def tearDown(self):
        self.environment.stop()

    def test_missing_database_url_skips_connections(self):
        with patch.object(psycopg2, "connect") as connect:
            manager = CredentialsManager()

        connect.assert_not_called()
        self.assertIsNone(manager.get_credential("earthdata", "username"))

    def test_unavailable_database_is_retried_after_backoff(self):
        database_url = "postgresql://unavailable-test"
        credentials_manager._DATABASE_RETRY_AFTER.pop(database_url, None)
        try:
            with patch.dict(os.environ, {"DATABASE_URL": database_url}):
                with patch.object(
                    psycopg2,
                    "connect",
                    side_effect=psycopg2.OperationalError("offline"),
                ) as connect:
                    manager = CredentialsManager()
                    self.assertIsNone(manager.get_credential("earthdata", "username"))

            self.assertEqual(connect.call_count, 1)
        finally:
            credentials_manager._DATABASE_RETRY_AFTER.pop(database_url, None)


if __name__ == "__main__":
    unittest.main()
