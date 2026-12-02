#!/usr/bin/env python3
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db_adapter import PostgreSQLConnection, apply_postgres_migrations

SOURCE = Path(os.environ.get('GV_DB', ROOT / 'data' / 'good-vibes.db'))
STORAGE = Path(os.environ.get('GV_STORAGE_DIR', ROOT / 'data'))
DSN = os.environ.get('GV_DATABASE_URL') or os.environ.get('DATABASE_URL')

TABLE_ORDER = [
    'settings', 'admin_users', 'customers', 'categories', 'products', 'variants',
    'coupons', 'orders', 'order_items', 'coupon_redemptions', 'order_history',
    'order_tracking_history', 'customer_order_notifications', 'notifications',
    'audit_logs', 'payments', 'payment_events', 'campaigns', 'payment_proofs',
    'reviews', 'return_requests', 'messages', 'offers', 'order_offers', 'sessions',
]
SERIAL_TABLES = {
    'admin_users', 'audit_logs', 'campaigns', 'categories',
    'coupon_redemptions', 'coupons', 'customer_order_notifications',
    'customers', 'messages', 'notifications', 'offers', 'order_history',
    'order_items', 'order_offers', 'order_tracking_history', 'payments',
    'payment_proofs', 'return_requests', 'reviews', 'variants',
}


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def main():
    if not DSN:
        raise SystemExit('Set GV_DATABASE_URL or DATABASE_URL')
    if not SOURCE.is_file():
        raise SystemExit('SQLite source not found: %s' % SOURCE)

    backup_dir = Path(os.environ.get('GV_BACKUP_DIR', ROOT / 'data' / 'backups'))
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = backup_dir / ('good-vibes-' + stamp + '.db')
    src = sqlite3.connect(str(SOURCE))
    try:
        integrity = src.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise SystemExit('Source integrity check failed: ' + str(integrity))
        backup_db = sqlite3.connect(str(backup))
        try:
            src.backup(backup_db)
        finally:
            backup_db.close()

        src.close()
        src = sqlite3.connect(str(backup))

        tables = [r[0] for r in src.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        missing_schema = set(tables) - set(TABLE_ORDER)
        if missing_schema:
            raise SystemExit('Schema mapping missing tables: ' + ', '.join(sorted(missing_schema)))

        proof_dir = STORAGE / 'proofs'
        missing_proofs = [
            row[0] for row in src.execute('SELECT file FROM payment_proofs')
            if not (proof_dir / Path(row[0]).name).is_file()
        ]
        if missing_proofs:
            raise SystemExit('Payment proof files missing from storage: ' + ', '.join(missing_proofs))

        dsn = DSN
        if dsn.startswith('postgres://'):
            dsn = 'postgresql://' + dsn[len('postgres://'):]
        conn = PostgreSQLConnection(dsn)
        try:
            apply_postgres_migrations(conn, ROOT / 'migrations')
            occupied = []
            for table in TABLE_ORDER:
                exists = conn.execute(
                    'SELECT to_regclass(current_schema() || \'.\' || ?) AS relation',
                    (table,),
                ).fetchone()['relation']
                if exists and conn.execute(
                    'SELECT COUNT(*) AS count FROM ' + quote(table)
                ).fetchone()['count']:
                    occupied.append(table)
            if occupied:
                raise SystemExit(
                    'Destination contains application data; refusing import: ' +
                    ', '.join(occupied)
                )

            conn.execute('BEGIN')
            try:
                for table in TABLE_ORDER:
                    columns = [r[1] for r in src.execute(
                        'PRAGMA table_info("%s")' % table
                    )]
                    if not columns:
                        continue
                    rows = src.execute(
                        'SELECT ' + ','.join(quote(c) for c in columns) +
                        ' FROM ' + quote(table)
                    ).fetchall()
                    if rows:
                        placeholders = ','.join(['?'] * len(columns))
                        insert = (
                            'INSERT INTO ' + quote(table) + '(' +
                            ','.join(quote(c) for c in columns) +
                            ') VALUES (' + placeholders + ')'
                        )
                        conn.executemany(insert, rows)

                for table in TABLE_ORDER:
                    if table not in SERIAL_TABLES:
                        continue
                    columns = src.execute(
                        'PRAGMA table_info("%s")' % table
                    ).fetchall()
                    for column in columns:
                        if column[5] == 1:
                            conn.execute(
                                'SELECT setval(pg_get_serial_sequence(?,?), '
                                'COALESCE(MAX(' + quote(column[1]) + '),1), '
                                'MAX(' + quote(column[1]) + ') IS NOT NULL) '
                                'FROM ' + quote(table),
                                (conn.execute('SELECT current_schema() AS name').fetchone()['name'] + '.' + table, column[1]),
                            )
                            break
                conn.execute('COMMIT')
            except BaseException:
                if conn.in_transaction:
                    conn.execute('ROLLBACK')
                raise
        finally:
            conn.close()
    finally:
        src.close()

    print('Backup:', backup)
    print('Source integrity:', integrity)
    print('Migrated source:', SOURCE)
    print('Timestamp:', datetime.now().isoformat(timespec='seconds'))
    print('Tables:', len(tables))
    print('Payment proof files left in place:', len(list((STORAGE / 'proofs').glob('*'))))


if __name__ == '__main__':
    main()
