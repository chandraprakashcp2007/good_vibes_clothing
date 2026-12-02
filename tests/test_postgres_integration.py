import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

TEST_DSN = os.environ.get('GV_TEST_DATABASE_URL')


@unittest.skipUnless(TEST_DSN, 'set GV_TEST_DATABASE_URL to an authorized disposable PostgreSQL database')
class PostgreSQLIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_conn = psycopg.connect(TEST_DSN, autocommit=True)

    @classmethod
    def tearDownClass(cls):
        cls.admin_conn.close()

    def setUp(self):
        self.schema = 'good-vibes_test_' + uuid4().hex[:16]
        self.admin_conn.execute(
            sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema))
        )
        self.dsn = make_conninfo(
            TEST_DSN, options='-csearch_path=' + self.schema
        )
        self.temp = tempfile.TemporaryDirectory(prefix='good-vibes-postgres-test-')
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.drop_schema)

    def drop_schema(self):
        self.admin_conn.execute(
            sql.SQL('DROP SCHEMA IF EXISTS {} CASCADE').format(sql.Identifier(self.schema))
        )

    def run_script(self, script, extra_env=None):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ)
        env.update({
            'GV_DATABASE_URL': self.dsn,
            'GV_DB': str(Path(self.temp.name) / 'unused.db'),
            'GV_STORAGE_DIR': str(Path(self.temp.name) / 'storage'),
            'GV_HOST': '127.0.0.1',
            'GV_PORT': str(port),
            'TEST_PORT': str(port),
        })
        env.pop('DATABASE_URL', None)
        env.update(extra_env or {})
        result = subprocess.run(
            [sys.executable, str(ROOT / 'tests' / script)],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=360,
        )
        self.assertEqual(
            result.returncode, 0,
            'PostgreSQL test failed:\n' + result.stdout[-3000:] + result.stderr[-3000:],
        )

    def test_order_tracking_and_owner_flows_on_postgresql(self):
        self.run_script('test_order_tracking.py')

    def test_coupon_stock_and_offer_concurrency_on_postgresql(self):
        self.run_script('test_offers.py')

    def test_migration_from_a_copy_of_sqlite_database(self):
        source = ROOT / 'data' / 'good-vibes.db'
        copy_db = Path(self.temp.name) / 'good-vibes-copy.db'
        source_conn = sqlite3.connect(source)
        copy_conn = sqlite3.connect(copy_db)
        try:
            source_conn.backup(copy_conn)
        finally:
            copy_conn.close()
            source_conn.close()

        storage = Path(self.temp.name) / 'source-storage'
        shutil.copytree(ROOT / 'data' / 'proofs', storage / 'proofs')
        env = dict(os.environ)
        env.update({
            'GV_TEST_DATABASE_URL': TEST_DSN,
            'GV_DATABASE_URL': self.dsn,
            'GV_DB': str(copy_db),
            'GV_STORAGE_DIR': str(storage),
            'GV_BACKUP_DIR': str(Path(self.temp.name) / 'backups'),
        })
        env.pop('DATABASE_URL', None)
        migration = subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / 'migrate_sqlite_to_postgres.py')],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=180,
        )
        self.assertEqual(migration.returncode, 0, migration.stdout + migration.stderr)

        verification = subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / 'verify_database_migration.py')],
            cwd=ROOT, env=env, text=True, capture_output=True, timeout=180,
        )
        self.assertEqual(
            verification.returncode, 0, verification.stdout + verification.stderr,
        )
        for expected in (
            'products: source=56 destination=56',
            'variants: source=634 destination=634',
            'orders: source=4 destination=4',
            'customers: source=2 destination=2',
            'admin_users: source=1 destination=1',
            'coupons: source=5 destination=5',
            'payment_proofs: source=4 destination=4',
        ):
            self.assertIn(expected, verification.stdout)


if __name__ == '__main__':
    unittest.main()
