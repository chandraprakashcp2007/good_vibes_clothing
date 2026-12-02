#!/usr/bin/env python3
"""Idempotently copy DB-referenced local images to Supabase Storage."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import storage_adapter
from db_adapter import database_dsn
from scripts.backup_sqlite import create_backup
from server import sniff_image

SOURCE = Path(os.environ.get('GV_DB', ROOT / 'data' / 'good-vibes.db'))
STORAGE = Path(os.environ.get('GV_STORAGE_DIR', SOURCE.parent))
PRODUCT_IMAGE = re.compile(r'^/uploads/products/([A-Za-z0-9]{8,40}\.(?:jpg|png|webp))$')
PROOF_NAME = re.compile(r'^[A-Za-z0-9_-]{1,120}\.(?:jpg|png|webp)$')


def referenced_files(conn):
    product_files = set()
    for row in conn.execute('SELECT details FROM products'):
        try:
            details = json.loads(row['details'] or '{}')
        except (ValueError, TypeError):
            raise RuntimeError('A product has invalid image metadata')
        images = details.get('images', []) if isinstance(details, dict) else []
        if not isinstance(images, list):
            raise RuntimeError('A product has invalid image metadata')
        for value in images:
            if not isinstance(value, str) or not value.startswith('/uploads/products/'):
                continue
            match = PRODUCT_IMAGE.fullmatch(value)
            if not match:
                raise RuntimeError('A product image reference has an unsafe path')
            product_files.add(match.group(1))

    proof_files = {}
    for row in conn.execute('SELECT file,mime,size FROM payment_proofs ORDER BY id'):
        name = row['file']
        if not isinstance(name, str) or not PROOF_NAME.fullmatch(name):
            raise RuntimeError('A payment proof has an unsafe file reference')
        if name in proof_files and proof_files[name] != (row['mime'], row['size']):
            raise RuntimeError('Payment proof metadata conflicts for a shared file')
        proof_files[name] = (row['mime'], row['size'])
    return sorted(product_files), proof_files


def load_local_file(path, expected_mime=None, expected_size=None):
    if not path.is_file():
        raise RuntimeError('A referenced local file is missing')
    raw = path.read_bytes()
    sniffed = sniff_image(raw)
    if not sniffed or sniffed[1] != expected_mime and expected_mime is not None:
        raise RuntimeError('A referenced local image failed MIME validation')
    if path.suffix.lower() != '.' + sniffed[0]:
        raise RuntimeError('A referenced local image extension does not match its content')
    if not raw or len(raw) > storage_adapter.MAX_IMAGE_BYTES:
        raise RuntimeError('A referenced local image exceeds the allowed size')
    if expected_size is not None and len(raw) != expected_size:
        raise RuntimeError('A referenced payment proof does not match its recorded size')
    return raw, sniffed[1]


def verify_or_upload(bucket, key, raw, mime, verify_only):
    if storage_adapter.object_exists(bucket, key):
        stored = storage_adapter.read_object(bucket, key)
        if hashlib.sha256(stored).digest() != hashlib.sha256(raw).digest():
            raise RuntimeError('A Storage object conflicts with its local source')
        return 'existing'
    if verify_only:
        raise RuntimeError('A referenced Storage object is missing')
    storage_adapter.upload_object(bucket, key, raw, mime)
    stored = storage_adapter.read_object(bucket, key)
    if hashlib.sha256(stored).digest() != hashlib.sha256(raw).digest():
        raise RuntimeError('A Storage upload failed content verification')
    return 'uploaded'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-only', action='store_true', help='verify object bytes without uploading')
    parser.add_argument('--create-buckets', action='store_true', help='create only the two required buckets if absent')
    args = parser.parse_args()

    if database_dsn():
        raise SystemExit('GV_DB must point to the unchanged SQLite source; PostgreSQL is not used by this tool')
    if not SOURCE.is_file():
        raise SystemExit('SQLite source not found')
    if not storage_adapter.is_configured():
        raise SystemExit('Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in the server environment')

    backup = None
    if not args.verify_only:
        backup = create_backup(SOURCE, ROOT / 'data' / 'backups')

    source_uri = 'file:' + quote(str(SOURCE.resolve()), safe='/') + '?mode=ro'
    conn = sqlite3.connect(source_uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        if conn.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('SQLite integrity check failed')
        if conn.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('SQLite foreign-key validation failed')
        product_files, proof_files = referenced_files(conn)
    finally:
        conn.close()

    storage_adapter.ensure_bucket('product-images', public=True, create=args.create_buckets)
    storage_adapter.ensure_bucket('payment-proofs', public=False, create=args.create_buckets)

    totals = {'product_images': len(product_files), 'payment_proofs': len(proof_files), 'uploaded': 0, 'already_present': 0}
    for name in product_files:
        raw, mime = load_local_file(STORAGE / 'uploads' / 'products' / name)
        result = verify_or_upload('product-images', name, raw, mime, args.verify_only)
        totals['uploaded' if result == 'uploaded' else 'already_present'] += 1
    for name, (mime, size) in proof_files.items():
        raw, detected_mime = load_local_file(STORAGE / 'proofs' / name, mime, size)
        result = verify_or_upload('payment-proofs', name, raw, detected_mime, args.verify_only)
        totals['uploaded' if result == 'uploaded' else 'already_present'] += 1

    print(json.dumps({
        'backup_created': backup is not None,
        'source_preserved': True,
        'verification_only': args.verify_only,
        **totals,
    }, indent=2))


if __name__ == '__main__':
    main()
