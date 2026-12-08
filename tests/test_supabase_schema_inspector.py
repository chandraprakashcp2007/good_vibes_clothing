import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import inspect_supabase_schema as inspector


PROJECT_URL = 'https://eguuvoviirikhsuqoxkn.supabase.co'
DIRECT_DSN = 'postgresql://readonly@db.eguuvoviirikhsuqoxkn.supabase.co/postgres'


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows


class FakeConnection:
    instances = []

    def __init__(self, dsn):
        self.dsn = dsn
        self.commands = []
        self.__class__.instances.append(self)

    def execute(self, query, params=None):
        self.commands.append(query.strip())
        if query.startswith('SELECT current_schema()'):
            return FakeCursor({'name': 'public'})
        if 'to_regclass' in query:
            return FakeCursor({'buckets': None, 'objects': None})
        if query.startswith('SELECT c.relname'):
            return FakeCursor(rows=[])
        if 'information_schema.columns' in query:
            return FakeCursor(rows=[])
        if 'pg_constraint' in query:
            return FakeCursor(rows=[])
        if 'FROM pg_indexes' in query:
            return FakeCursor(rows=[])
        if 'FROM pg_policies' in query:
            return FakeCursor(rows=[])
        if query == 'COMMIT':
            return FakeCursor()
        if query in ('BEGIN', 'SET TRANSACTION READ ONLY'):
            return FakeCursor()
        raise AssertionError('Unexpected inventory query')

    def close(self):
        self.commands.append('CLOSE')


class SupabaseSchemaInspectorTests(unittest.TestCase):
    def setUp(self):
        FakeConnection.instances.clear()

    def test_dsn_must_identify_the_requested_project(self):
        pooler_dsn = (
            'postgresql://auditor.eguuvoviirikhsuqoxkn@'
            'aws-0-ap-south-1.pooler.supabase.com/postgres'
        )
        self.assertTrue(inspector.dsn_matches_project(DIRECT_DSN))
        self.assertTrue(inspector.dsn_matches_project(pooler_dsn))
        self.assertFalse(inspector.dsn_matches_project(
            'postgresql://readonly@db.other-project.supabase.co/postgres'
        ))

    def test_local_env_file_requires_private_permissions_and_allowed_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / '.env.migrate.local'
            env_file.write_text(
                'SUPABASE_URL=' + PROJECT_URL + '\n'
                'GV_DATABASE_URL="' + DIRECT_DSN + '"\n',
                encoding='utf-8',
            )
            env_file.chmod(0o600)
            self.assertEqual(
                inspector.read_local_env(env_file),
                {'SUPABASE_URL': PROJECT_URL, 'GV_DATABASE_URL': DIRECT_DSN},
            )
            if os.name != 'nt':
                env_file.chmod(0o644)
                with self.assertRaisesRegex(SystemExit, 'mode 0600'):
                    inspector.read_local_env(env_file)

    def test_uses_only_explicit_database_url_and_never_generic_fallback(self):
        output = io.StringIO()
        with patch.dict(os.environ, {
            'SUPABASE_URL': PROJECT_URL,
            'GV_DATABASE_URL': '',
            'DATABASE_URL': DIRECT_DSN,
        }, clear=False), \
                patch('sys.argv', ['inspect_supabase_schema.py']), \
                contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(SystemExit, 'Set GV_DATABASE_URL'):
                inspector.main()
        self.assertEqual(FakeConnection.instances, [])

    def test_inventory_runs_in_read_only_transaction_and_does_not_print_dsn(self):
        env_file = Path(inspector.ROOT) / '.env.migrate.local'
        with patch.object(inspector, 'ENV_FILE', env_file), \
                patch.object(inspector, 'PostgreSQLConnection', FakeConnection), \
                patch.dict(os.environ, {
                    'SUPABASE_URL': PROJECT_URL,
                    'GV_DATABASE_URL': DIRECT_DSN,
                    'DATABASE_URL': 'postgresql://unrelated',
                }, clear=False), \
                patch('sys.argv', ['inspect_supabase_schema.py']), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            inspector.main()

        conn = FakeConnection.instances[-1]
        self.assertEqual(
            conn.commands[:3],
            ['BEGIN', 'SET TRANSACTION READ ONLY', 'SELECT current_schema() AS name'],
        )
        self.assertIn('COMMIT', conn.commands)
        self.assertNotIn('readonly@', output.getvalue())


if __name__ == '__main__':
    unittest.main()
