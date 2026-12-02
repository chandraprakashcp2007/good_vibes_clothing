#!/usr/bin/env python3
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db_adapter import PostgreSQLConnection

SOURCE = Path(os.environ.get('GV_DB', ROOT / 'data' / 'good-vibes.db'))
STORAGE = Path(os.environ.get('GV_STORAGE_DIR', ROOT / 'data'))
DSN = os.environ.get('GV_DATABASE_URL') or os.environ.get('DATABASE_URL')


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def main():
    if not DSN:
        raise SystemExit('Set GV_DATABASE_URL or DATABASE_URL')
    if not SOURCE.is_file():
        raise SystemExit('SQLite source not found: %s' % SOURCE)

    src = sqlite3.connect(str(SOURCE))
    dst = PostgreSQLConnection(
        'postgresql://' + DSN[len('postgres://'):] if DSN.startswith('postgres://') else DSN
    )
    failures = []
    counts = {}
    try:
        integrity = src.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            failures.append('SQLite integrity check failed')
        fk_violations = src.execute('PRAGMA foreign_key_check').fetchall()
        if fk_violations:
            failures.append('SQLite foreign-key violations: %d' % len(fk_violations))

        tables = [r[0] for r in src.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        destination_tables = {
            r['tablename'] for r in dst.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname=current_schema()"
            ).fetchall()
        }

        for table in tables:
            if table not in destination_tables:
                failures.append('missing destination table: ' + table)
                continue
            src_info = src.execute('PRAGMA table_info(%s)' % quote(table)).fetchall()
            columns = [r[1] for r in src_info]
            primary_key = [r[1] for r in sorted((r for r in src_info if r[5]), key=lambda r: r[5])]
            if not primary_key:
                failures.append('source table has no primary key: ' + table)
                continue
            selected = ','.join(quote(c) for c in columns)
            ordering = ','.join(quote(c) for c in primary_key)
            src_rows = src.execute(
                'SELECT ' + selected + ' FROM ' + quote(table) + ' ORDER BY ' + ordering
            ).fetchall()
            dst_rows = dst.execute(
                'SELECT ' + selected + ' FROM ' + quote(table) + ' ORDER BY ' + ordering
            ).fetchall()
            counts[table] = (len(src_rows), len(dst_rows))
            if len(src_rows) != len(dst_rows):
                failures.append('%s count mismatch: %d != %d' % (table, len(src_rows), len(dst_rows)))
            elif any(tuple(row) != tuple(dst_row.values()) for row, dst_row in zip(src_rows, dst_rows)):
                failures.append(table + ' row data mismatch')

        unvalidated = dst.execute(
            "SELECT COUNT(*) AS count FROM pg_constraint "
            "WHERE contype='f' AND NOT convalidated"
        ).fetchone()['count']
        if unvalidated:
            failures.append('unvalidated PostgreSQL foreign keys: %d' % unvalidated)

        missing_proofs = [
            row[0] for row in src.execute('SELECT file FROM payment_proofs')
            if not (STORAGE / 'proofs' / Path(row[0]).name).is_file()
        ]
        if missing_proofs:
            failures.append('missing local payment proof files: %d' % len(missing_proofs))

        print('SQLite integrity:', integrity)
        print('SQLite foreign-key violations:', len(fk_violations))
        print('Compared tables:', len(counts), 'of', len(tables))
        for table in sorted(counts):
            print('%s: source=%d destination=%d' % (table, *counts[table]))
        print('Payment proof files missing locally:', len(missing_proofs))
        print('Unvalidated PostgreSQL foreign keys:', unvalidated)
        print('Failures:', len(failures))
        for failure in failures:
            print('FAIL', failure)
    finally:
        src.close()
        dst.close()
    raise SystemExit(1 if failures else 0)


if __name__ == '__main__':
    main()
