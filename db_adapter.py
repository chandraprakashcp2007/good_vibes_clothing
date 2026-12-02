import os
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            key = tuple(self.keys())[key]
        return super().__getitem__(key)


def _convert_qmarks(sql, has_params=True):
    out = []
    i = 0
    state = 'plain'
    dollar_tag = None
    while i < len(sql):
        char = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ''
        if state == 'plain':
            if char == "'":
                state = 'single'
            elif char == '"':
                state = 'double'
            elif char == '-' and nxt == '-':
                state = 'line_comment'
                out.append('--')
                i += 2
                continue
            elif char == '/' and nxt == '*':
                state = 'block_comment'
                out.append('/*')
                i += 2
                continue
            elif char == '$':
                match = re.match(r'\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$', sql[i:])
                if match:
                    dollar_tag = match.group(0)
                    state = 'dollar'
                    out.append(dollar_tag)
                    i += len(dollar_tag)
                    continue
            if char == '?' and has_params:
                out.append('%s')
            elif char == '%' and has_params:
                out.append('%%')
            else:
                out.append(char)
        elif state == 'single':
            out.append(char)
            if char == "'" and nxt == "'":
                out.append(nxt)
                i += 2
                continue
            if char == "'":
                state = 'plain'
            if char == '%' and has_params:
                out[-1] = '%%'
        elif state == 'double':
            out.append('%%' if char == '%' and has_params else char)
            if char == '"' and nxt == '"':
                out.append(nxt)
                i += 2
                continue
            if char == '"':
                state = 'plain'
        elif state == 'line_comment':
            out.append('%%' if char == '%' and has_params else char)
            if char == '\n':
                state = 'plain'
        elif state == 'block_comment':
            if char == '/' and nxt == '*':
                out.append('/*')
                i += 2
                continue
            if char == '*' and nxt == '/':
                out.append('*/')
                i += 2
                state = 'plain'
                continue
            out.append('%%' if char == '%' and has_params else char)
        else:
            if sql.startswith(dollar_tag, i):
                out.append(dollar_tag)
                i += len(dollar_tag)
                state = 'plain'
                continue
            out.append('%%' if char == '%' and has_params else char)
        i += 1
    return ''.join(out)


def _split_sql(sql):
    statements = []
    start = 0
    i = 0
    state = 'plain'
    dollar_tag = None
    while i < len(sql):
        char = sql[i]
        nxt = sql[i + 1] if i + 1 < len(sql) else ''
        if state == 'plain':
            if char == "'":
                state = 'single'
            elif char == '"':
                state = 'double'
            elif char == '-' and nxt == '-':
                state = 'line_comment'
                i += 2
                continue
            elif char == '/' and nxt == '*':
                state = 'block_comment'
                i += 2
                continue
            elif char == '$':
                match = re.match(r'\$[A-Za-z_][A-Za-z_0-9]*\$|\$\$', sql[i:])
                if match:
                    dollar_tag = match.group(0)
                    state = 'dollar'
                    i += len(dollar_tag)
                    continue
            elif char == ';':
                statement = sql[start:i].strip()
                if statement:
                    statements.append(statement)
                start = i + 1
        elif state == 'single':
            if char == "'" and nxt == "'":
                i += 2
                continue
            if char == "'":
                state = 'plain'
        elif state == 'double':
            if char == '"' and nxt == '"':
                i += 2
                continue
            if char == '"':
                state = 'plain'
        elif state == 'line_comment':
            if char == '\n':
                state = 'plain'
        elif state == 'block_comment':
            if char == '*' and nxt == '/':
                i += 2
                state = 'plain'
                continue
        elif sql.startswith(dollar_tag, i):
            i += len(dollar_tag)
            state = 'plain'
            continue
        i += 1
    tail = sql[start:].strip()
    if tail:
        statements.append(tail)
    return statements


class PostgreSQLCursor:
    def __init__(self, cursor, psycopg):
        self._cursor = cursor
        self._psycopg = psycopg

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def _row(self, row):
        return None if row is None else Row(row)

    def execute(self, sql, params=None):
        if params is not None:
            params = tuple(params) if isinstance(params, (list, tuple)) else (params,)
        sql = _convert_qmarks(sql, params is not None)
        try:
            self._cursor.execute(sql, params)
        except self._psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        return self

    def executemany(self, sql, rows):
        sql = _convert_qmarks(sql)
        try:
            self._cursor.executemany(sql, rows)
        except self._psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        return self

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class PostgreSQLConnection:
    kind = 'postgresql'

    def __init__(self, dsn):
        import psycopg
        from psycopg.rows import dict_row

        self._psycopg = psycopg
        options = {
            'autocommit': True,
            'row_factory': dict_row,
            'prepare_threshold': None,
            'connect_timeout': 10,
        }
        if os.environ.get('SUPABASE_URL') or os.environ.get('VERCEL_ENV') in ('preview', 'production'):
            options['sslmode'] = 'require'
        self._conn = psycopg.connect(dsn, **options)
        self.in_transaction = False

    def execute(self, sql, params=None):
        command = sql.strip().rstrip(';').upper()
        if command in ('BEGIN', 'BEGIN IMMEDIATE'):
            if self.in_transaction:
                raise RuntimeError('A transaction is already active')
            self._conn.execute('BEGIN')
            self.in_transaction = True
            return PostgreSQLCursor(self._conn.cursor(), self._psycopg)
        if command == 'COMMIT':
            if self.in_transaction:
                self._conn.execute('COMMIT')
                self.in_transaction = False
            return PostgreSQLCursor(self._conn.cursor(), self._psycopg)
        if command == 'ROLLBACK':
            if self.in_transaction:
                self._conn.execute('ROLLBACK')
                self.in_transaction = False
            return PostgreSQLCursor(self._conn.cursor(), self._psycopg)
        return PostgreSQLCursor(self._conn.cursor(), self._psycopg).execute(sql, params)

    def executemany(self, sql, rows):
        return PostgreSQLCursor(self._conn.cursor(), self._psycopg).executemany(sql, rows)

    def executescript(self, sql):
        for statement in _split_sql(sql):
            self.execute(statement)

    def close(self):
        try:
            if self.in_transaction and not self._conn.closed:
                self._conn.execute('ROLLBACK')
        finally:
            self.in_transaction = False
            self._conn.close()


def apply_postgres_migrations(conn, migration_dir):
    conn.execute('BEGIN')
    try:
        conn.execute('SELECT pg_advisory_xact_lock(1095585538, 0)')
        conn.execute(
            'CREATE TABLE IF NOT EXISTS schema_migrations('
            'version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)'
        )
        for path in sorted(Path(migration_dir).glob('*.sql')):
            version = path.name
            if conn.execute(
                'SELECT 1 FROM schema_migrations WHERE version=?', (version,)
            ).fetchone():
                continue
            conn.executescript(path.read_text(encoding='utf-8'))
            conn.execute(
                'INSERT INTO schema_migrations(version,applied_at) VALUES(?,?)',
                (version, datetime.now(timezone.utc).isoformat(timespec='seconds')),
            )
        conn.execute('COMMIT')
    except BaseException:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        raise


def database_dsn():
    return os.environ.get('GV_DATABASE_URL') or os.environ.get('DATABASE_URL')


def open_database(sqlite_path):
    dsn = database_dsn()
    if dsn:
        if dsn.startswith('postgres://'):
            dsn = 'postgresql://' + dsn[len('postgres://'):]
        return PostgreSQLConnection(dsn)

    conn = sqlite3.connect(sqlite_path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    conn.execute('PRAGMA journal_mode=WAL')
    return conn
