#!/usr/bin/env python3
import os
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(os.environ.get('GV_DB', ROOT / 'data' / 'good-vibes.db'))
DEST_DIR = ROOT / 'data' / 'backups'


def create_backup(source=SOURCE, destination_dir=DEST_DIR):
    source = Path(source)
    destination_dir = Path(destination_dir)
    if not source.is_file():
        raise RuntimeError('SQLite source not found')
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    destination = destination_dir / ('good-vibes-' + stamp + '.db')
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(destination))
    try:
        integrity = src.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise RuntimeError('SQLite integrity check failed')
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('SQLite backup integrity check failed')
    finally:
        src.close()
        dst.close()
    return destination


def main():
    destination = create_backup()
    print(destination)


if __name__ == '__main__':
    main()
