import unittest
import sys
import os
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from db_adapter import PostgreSQLConnection, PostgreSQLCursor, Row, _convert_qmarks, _split_sql


class CursorStub:
    def __init__(self):
        self.query = None
        self.params = None
        self.rowcount = 1

    def execute(self, query, params):
        self.query = query
        self.params = params

    def fetchone(self):
        return {'id': 42, 'name': 'GOOD VIBES'}


class PsycopgStub:
    class IntegrityError(Exception):
        pass


class DatabaseAdapterTests(unittest.TestCase):
    def test_qmark_conversion_skips_literals_identifiers_and_comments(self):
        sql = "SELECT ?, '?', \"?\", $$?; %$$ -- ? %\n, ?"
        self.assertEqual(
            _convert_qmarks(sql),
            "SELECT %s, '?', \"?\", $$?; %%$$ -- ? %%\n, %s",
        )

    def test_sql_script_split_keeps_quoted_semicolons(self):
        self.assertEqual(
            _split_sql("CREATE TABLE a(x TEXT DEFAULT ';'); -- ;\nINSERT INTO a VALUES('x;y');"),
            ["CREATE TABLE a(x TEXT DEFAULT ';')", "-- ;\nINSERT INTO a VALUES('x;y')"],
        )

    def test_postgres_cursor_preserves_sqlite_row_access_shape(self):
        cursor = CursorStub()
        result = PostgreSQLCursor(cursor, PsycopgStub)
        result.execute('SELECT ? AS id, ? AS name', (42, 'GOOD VIBES'))
        row = result.fetchone()
        self.assertEqual(cursor.query, 'SELECT %s AS id, %s AS name')
        self.assertEqual(cursor.params, (42, 'GOOD VIBES'))
        self.assertEqual(row['id'], 42)
        self.assertEqual(row[0], 42)
        self.assertEqual(dict(row), {'id': 42, 'name': 'GOOD VIBES'})
        self.assertEqual(Row({'x': 1})[0], 1)

    def test_percent_literals_are_escaped_for_psycopg(self):
        self.assertEqual(_convert_qmarks("SELECT '%' WHERE x LIKE ?"), "SELECT '%%' WHERE x LIKE %s")

    def test_sql_without_parameters_keeps_percent_and_question_mark_literals(self):
        sql = "SELECT '100%', '?' -- retain % and ?\n"
        self.assertEqual(_convert_qmarks(sql, has_params=False), sql)

    def test_supabase_connections_use_tls_without_prepared_statements(self):
        connect = Mock()
        psycopg = SimpleNamespace(connect=connect)
        row_factory = object()
        rows = SimpleNamespace(dict_row=row_factory)
        with patch.dict(sys.modules, {'psycopg': psycopg, 'psycopg.rows': rows}):
            with patch.dict(os.environ, {
                'SUPABASE_URL': 'https://eguuvoviirikhsuqoxkn.supabase.co',
                'VERCEL_ENV': 'production',
            }, clear=True):
                PostgreSQLConnection('postgresql://test')
        connect.assert_called_once_with(
            'postgresql://test',
            autocommit=True,
            row_factory=row_factory,
            prepare_threshold=None,
            connect_timeout=10,
            sslmode='require',
        )

    def test_connection_is_closed_even_if_rollback_fails(self):
        connection = SimpleNamespace(
            closed=False,
            execute=Mock(side_effect=RuntimeError('connection is broken')),
            close=Mock(),
        )
        wrapper = object.__new__(PostgreSQLConnection)
        wrapper._conn = connection
        wrapper.in_transaction = True
        with self.assertRaisesRegex(RuntimeError, 'connection is broken'):
            wrapper.close()
        connection.close.assert_called_once_with()
        self.assertFalse(wrapper.in_transaction)


if __name__ == '__main__':
    unittest.main()
