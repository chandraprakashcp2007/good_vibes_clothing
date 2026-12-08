import os
import unittest
from unittest.mock import patch

import storage_adapter


class Response:
    headers = {}

    def __init__(self, data=b''):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.data


class StorageAdapterTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {
            'SUPABASE_URL': 'https://eguuvoviirikhsuqoxkn.supabase.co',
            'SUPABASE_SERVICE_ROLE_KEY': 'unit-test-only',
            'VERCEL_ENV': 'development',
        }, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_partial_credentials_fail_closed(self):
        os.environ.pop('SUPABASE_SERVICE_ROLE_KEY')
        with self.assertRaises(storage_adapter.StorageError):
            storage_adapter.is_configured()

    def test_object_keys_reject_traversal_and_unsafe_characters(self):
        for key in ('../proof.png', 'proof/../../image.png', '/absolute.png', 'a\\b.png', 'space name.png'):
            with self.subTest(key=key), self.assertRaises(storage_adapter.StorageError):
                storage_adapter._key(key)

    def test_upload_checks_size_extension_and_mime_before_network(self):
        with patch.object(storage_adapter, 'urlopen') as request:
            with self.assertRaises(storage_adapter.StorageError):
                storage_adapter.upload_object('product-images', 'a1b2c3d4.png', b'\x89PNG\r\n\x1a\n', 'image/jpeg')
            with self.assertRaises(storage_adapter.StorageError):
                storage_adapter.upload_object('payment-proofs', 'a1b2c3d4.jpg', b'x' * (storage_adapter.MAX_IMAGE_BYTES + 1), 'image/jpeg')
            request.assert_not_called()

    def test_upload_uses_authenticated_non_overwriting_storage_request(self):
        with patch.object(storage_adapter, 'urlopen', return_value=Response()) as urlopen:
            storage_adapter.upload_object(
                'product-images', 'a1b2c3d4.png', b'\x89PNG\r\n\x1a\n', 'image/png'
            )
        request = urlopen.call_args.args[0]
        self.assertEqual(request.method, 'POST')
        self.assertEqual(request.full_url, 'https://eguuvoviirikhsuqoxkn.supabase.co/storage/v1/object/product-images/a1b2c3d4.png')
        self.assertEqual(request.get_header('X-upsert'), 'false')
        self.assertEqual(request.get_header('Authorization'), 'Bearer unit-test-only')

    def test_missing_bucket_is_created_after_confirming_absence(self):
        with patch.object(
            storage_adapter,
            '_json_request',
            side_effect=[
                storage_adapter.StorageError('missing bucket', 400),
                [],
                None,
                {'id': 'product-images', 'public': True},
            ],
        ) as request:
            result = storage_adapter.ensure_bucket('product-images', public=True, create=True)

        self.assertEqual(result['public'], True)
        self.assertEqual(request.call_args_list[0].args, ('GET', 'bucket/product-images'))
        self.assertEqual(request.call_args_list[1].args, ('GET', 'bucket'))
        self.assertEqual(
            request.call_args_list[2].args,
            ('POST', 'bucket', {'id': 'product-images', 'name': 'product-images', 'public': True}),
        )
        self.assertEqual(request.call_args_list[3].args, ('GET', 'bucket/product-images'))

    def test_existing_bucket_is_not_recreated_when_lookup_returns_400(self):
        existing = {'id': 'product-images', 'public': True}
        with patch.object(
            storage_adapter,
            '_json_request',
            side_effect=[storage_adapter.StorageError('lookup failed', 400), [existing]],
        ) as request:
            result = storage_adapter.ensure_bucket('product-images', public=True, create=True)

        self.assertEqual(result, existing)
        self.assertEqual(request.call_count, 2)

    def test_proof_bucket_must_be_private(self):
        with patch.object(storage_adapter, '_json_request', return_value={'public': False}):
            self.assertEqual(
                storage_adapter.ensure_bucket('payment-proofs', public=False)['public'],
                False,
            )
        with self.assertRaises(storage_adapter.StorageError):
            storage_adapter.ensure_bucket('payment-proofs', public=True)

    def test_storage_errors_do_not_include_remote_response_body(self):
        from urllib.error import HTTPError

        failure = HTTPError('https://example.invalid', 500, 'failure', {}, None)
        with patch.object(storage_adapter, 'urlopen', side_effect=failure):
            with self.assertRaises(storage_adapter.StorageError) as raised:
                storage_adapter.read_object('payment-proofs', 'order-123.png')
        self.assertEqual(raised.exception.status, 500)
        self.assertNotIn('example.invalid', str(raised.exception))
        failure.close()


if __name__ == '__main__':
    unittest.main()
