#!/usr/bin/env python3
"""Read-only inventory of the requested Supabase project's schema and Storage."""
import argparse
import json
import os
import re
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from db_adapter import PostgreSQLConnection

EXPECTED_PROJECT_REF = 'eguuvoviirikhsuqoxkn'
ENV_FILE = ROOT / '.env.migrate.local'
ENV_KEYS = {'GV_DATABASE_URL', 'SUPABASE_URL'}


def read_local_env(path=ENV_FILE):
    path = Path(path)
    if not path.exists():
        return {}
    if os.name != 'nt' and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SystemExit('Local migration environment file must have mode 0600')

    values = {}
    for line_number, raw_line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        key, separator, value = line.partition('=')
        key = key.strip()
        if not separator or key not in ENV_KEYS or not re.fullmatch(r'[A-Z_]+', key):
            raise SystemExit('Invalid local migration environment entry at line %d' % line_number)
        value = value.strip()
        if value[:1] in ("'", '"'):
            if len(value) < 2 or value[-1] != value[0]:
                raise SystemExit('Invalid quoted value in local migration environment file')
            value = value[1:-1]
        if not value or key in values:
            raise SystemExit('Missing or duplicate value in local migration environment file')
        values[key] = value
    return values


def dsn_matches_project(dsn):
    try:
        parsed = urlsplit(dsn)
        host = (parsed.hostname or '').lower()
        username = unquote(parsed.username or '').lower()
    except ValueError:
        return False
    return EXPECTED_PROJECT_REF in host or username.endswith('.' + EXPECTED_PROJECT_REF)


def storage_inventory(conn):
    relations = conn.execute(
        "SELECT to_regclass('storage.buckets') AS buckets,"
        "to_regclass('storage.objects') AS objects"
    ).fetchone()
    if not relations['buckets'] or not relations['objects']:
        return {'available': False, 'reason': 'Supabase Storage catalog tables are absent'}

    privileges = conn.execute(
        "SELECT has_table_privilege(current_user,'storage.buckets','SELECT') AS buckets,"
        "has_table_privilege(current_user,'storage.objects','SELECT') AS objects"
    ).fetchone()
    if not privileges['buckets'] or not privileges['objects']:
        return {'available': False, 'reason': 'Current database role cannot read Storage catalog'}

    buckets = conn.execute(
        'SELECT id,name,public,file_size_limit,allowed_mime_types '
        'FROM storage.buckets ORDER BY name'
    ).fetchall()
    object_counts = conn.execute(
        'SELECT bucket_id,COUNT(*) AS count FROM storage.objects '
        'GROUP BY bucket_id ORDER BY bucket_id'
    ).fetchall()
    return {
        'available': True,
        'buckets': [dict(row) for row in buckets],
        'object_counts': [dict(row) for row in object_counts],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--env-file',
        type=Path,
        default=ENV_FILE,
        help='local 0600 env file (default: .env.migrate.local)',
    )
    args = parser.parse_args()
    for key, value in read_local_env(args.env_file).items():
        os.environ.setdefault(key, value)

    supabase_url = os.environ.get('SUPABASE_URL', '')
    host = urlsplit(supabase_url).hostname or ''
    if host.split('.')[0] != EXPECTED_PROJECT_REF:
        raise SystemExit('SUPABASE_URL must identify the requested Supabase project')
    dsn = os.environ.get('GV_DATABASE_URL', '')
    if not dsn:
        raise SystemExit('Set GV_DATABASE_URL to an authorized connection')
    if not dsn_matches_project(dsn):
        raise SystemExit('GV_DATABASE_URL does not identify the requested Supabase project')

    conn = PostgreSQLConnection(dsn)
    try:
        conn.execute('BEGIN')
        conn.execute('SET TRANSACTION READ ONLY')
        schema = conn.execute('SELECT current_schema() AS name').fetchone()['name']
        relations = conn.execute(
            "SELECT c.relname AS name,c.relkind,c.relrowsecurity AS row_security,"
            "c.relforcerowsecurity AS force_row_security "
            "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname=? AND c.relkind IN ('r','p','v','m') ORDER BY c.relname",
            (schema,),
        ).fetchall()
        columns = conn.execute(
            'SELECT table_name,column_name,ordinal_position,data_type,is_nullable,'
            'column_default FROM information_schema.columns '
            'WHERE table_schema=? ORDER BY table_name,ordinal_position',
            (schema,),
        ).fetchall()
        constraints = conn.execute(
            "SELECT t.relname AS table_name,k.conname AS name,k.contype AS type,"
            "pg_get_constraintdef(k.oid) AS definition "
            "FROM pg_constraint k JOIN pg_class t ON t.oid=k.conrelid "
            "JOIN pg_namespace n ON n.oid=t.relnamespace "
            'WHERE n.nspname=? ORDER BY t.relname,k.conname',
            (schema,),
        ).fetchall()
        indexes = conn.execute(
            'SELECT tablename,indexname,indexdef FROM pg_indexes '
            'WHERE schemaname=? ORDER BY tablename,indexname',
            (schema,),
        ).fetchall()
        policies = conn.execute(
            'SELECT schemaname,tablename,policyname,permissive,roles,cmd,qual,with_check '
            "FROM pg_policies WHERE schemaname IN (?, 'storage') "
            'ORDER BY schemaname,tablename,policyname',
            (schema,),
        ).fetchall()
        storage = storage_inventory(conn)

        counts = {}
        for relation in relations:
            if relation['relkind'] not in ('r', 'p'):
                continue
            table = '"' + relation['name'].replace('"', '""') + '"'
            counts[relation['name']] = conn.execute(
                'SELECT COUNT(*) AS count FROM ' + table
            ).fetchone()['count']

        result = {
            'project_ref': EXPECTED_PROJECT_REF,
            'schema': schema,
            'captured_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'relations': [dict(row) for row in relations],
            'row_counts': counts,
            'columns': [dict(row) for row in columns],
            'constraints': [dict(row) for row in constraints],
            'indexes': [dict(row) for row in indexes],
            'rls_policies': [dict(row) for row in policies],
            'storage_inventory': storage,
        }
        conn.execute('COMMIT')
        print(json.dumps(result, indent=2, default=str))
    finally:
        conn.close()


if __name__ == '__main__':
    main()
