import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import migrate_storage


class StorageMigrationTests(unittest.TestCase):
    def test_referenced_local_paths_are_collected_and_unsafe_paths_refused(self):
        conn = sqlite3.connect(':memory:')
        conn.row_factory = sqlite3.Row
        conn.executescript(
            'CREATE TABLE products(details TEXT);'
            'CREATE TABLE payment_proofs(id INTEGER PRIMARY KEY,file TEXT,mime TEXT,size INTEGER);'
        )
        conn.execute(
            'INSERT INTO products(details) VALUES(?)',
            ('{"images":["/uploads/products/abcdef12.png"]}',),
        )
        conn.execute(
            'INSERT INTO payment_proofs VALUES(?,?,?,?)',
            (1, 'order-123.png', 'image/png', 8),
        )
        self.assertEqual(
            migrate_storage.referenced_files(conn),
            (['abcdef12.png'], {'order-123.png': ('image/png', 8)}),
        )
        conn.execute(
            'INSERT INTO products(details) VALUES(?)',
            ('{"images":["/uploads/products/../private.png"]}',),
        )
        with self.assertRaisesRegex(RuntimeError, 'unsafe path'):
            migrate_storage.referenced_files(conn)
        conn.close()

    def test_existing_object_must_match_local_bytes_and_is_never_overwritten(self):
        with patch.object(migrate_storage.storage_adapter, 'object_exists', return_value=True), \
                patch.object(migrate_storage.storage_adapter, 'read_object', return_value=b'different'), \
                patch.object(migrate_storage.storage_adapter, 'upload_object') as upload:
            with self.assertRaisesRegex(RuntimeError, 'conflicts'):
                migrate_storage.verify_or_upload(
                    'payment-proofs', 'order-123.png', b'local', 'image/png', False
                )
        upload.assert_not_called()

    def test_verify_only_fails_on_missing_objects_without_uploading(self):
        with patch.object(migrate_storage.storage_adapter, 'object_exists', return_value=False), \
                patch.object(migrate_storage.storage_adapter, 'upload_object') as upload:
            with self.assertRaisesRegex(RuntimeError, 'missing'):
                migrate_storage.verify_or_upload(
                    'product-images', 'abcdef12.png', b'image', 'image/png', True
                )
        upload.assert_not_called()

    def test_backup_is_integrity_checked_and_preserves_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.db'
            destination_dir = Path(directory) / 'backups'
            conn = sqlite3.connect(source)
            conn.execute('CREATE TABLE record(id INTEGER PRIMARY KEY,value TEXT)')
            conn.execute('INSERT INTO record VALUES(1,?)', ('preserved',))
            conn.commit()
            conn.close()
            backup = migrate_storage.create_backup(source, destination_dir)
            for path in (source, backup):
                conn = sqlite3.connect(path)
                self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                self.assertEqual(conn.execute('SELECT * FROM record').fetchall(), [(1, 'preserved')])
                conn.close()
            self.assertNotEqual(source, backup)


if __name__ == '__main__':
    unittest.main()
