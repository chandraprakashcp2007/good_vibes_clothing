import io
import os
import unittest
from unittest.mock import patch

from api import index
import server


class VercelRuntimeTests(unittest.TestCase):
    def tearDown(self):
        index._INITIALIZED = False

    def test_wsgi_bridge_preserves_http_methods_and_health_routes(self):
        requests = (
            ('GET', b'', '200 OK'),
            ('HEAD', b'', '200 OK'),
            ('POST', b'{', '400 Bad Request'),
            ('PATCH', b'{', '400 Bad Request'),
            ('DELETE', b'{', '400 Bad Request'),
        )
        with patch.object(index, 'initialize_serverless'):
            for method, body, expected in requests:
                status = []
                environ = {
                    'REQUEST_METHOD': method,
                    'PATH_INFO': '/healthz',
                    'QUERY_STRING': '',
                    'CONTENT_LENGTH': str(len(body)),
                    'HTTP_HOST': 'localhost',
                    'REMOTE_ADDR': '127.0.0.1',
                    'wsgi.input': io.BytesIO(body),
                }
                with self.subTest(method=method):
                    response = index.handler(environ, lambda value, headers: status.append((value, headers)))
                    self.assertTrue(status[0][0].startswith(expected))
                    if method == 'GET':
                        self.assertEqual(b''.join(response), b'{"ok": true}')
                    elif method == 'HEAD':
                        self.assertEqual(b''.join(response), b'')

    def test_initialization_runs_once_per_function_process(self):
        index._INITIALIZED = False
        with patch.object(index, 'initialize_serverless') as initialize:
            index._ensure_initialized()
            index._ensure_initialized()
        initialize.assert_called_once_with()

    def test_local_vercel_initialization_uses_non_seeding_path(self):
        with patch.dict(os.environ, {'VERCEL_ENV': 'development'}, clear=True):
            with patch.object(server, 'init') as initialize:
                server.initialize_serverless()
        initialize.assert_called_once_with(seed=False)

    def test_hosted_initialization_requires_secure_cookies(self):
        with patch.dict(os.environ, {'VERCEL_ENV': 'production', 'GV_SECURE': '0'}, clear=True):
            with self.assertRaises(server.ServerlessInitializationError) as raised:
                server.initialize_serverless()
        self.assertEqual(raised.exception.stage, 'configuration')
        self.assertRegex(str(raised.exception.__cause__), 'GV_SECURE')

    def test_hosted_initialization_tags_database_connection_failures(self):
        error = type('OperationalError', (Exception,), {'sqlstate': '08001'})(
            'must not be included in logs'
        )
        env = {
            'VERCEL_ENV': 'production',
            'GV_SECURE': '1',
            'GV_DATABASE_URL': 'postgresql://not-a-real-credential',
            'SUPABASE_URL': 'https://eguuvoviirikhsuqoxkn.supabase.co',
            'SUPABASE_SERVICE_ROLE_KEY': 'test-only-placeholder',
        }
        with patch.dict(os.environ, env, clear=True):
            with patch.object(server.storage_adapter, 'ensure_bucket'):
                with patch.object(server, 'db', side_effect=error):
                    with self.assertRaises(server.ServerlessInitializationError) as raised:
                        server.initialize_serverless()
        self.assertEqual(raised.exception.stage, 'database_connect')
        self.assertIs(raised.exception.__cause__, error)

    def test_initialization_log_contains_safe_diagnostics_not_exception_text(self):
        error = type('OperationalError', (Exception,), {'sqlstate': '08001'})(
            'connection timed out at postgresql://owner:uri-secret@db.example/store '
            'password=must-not-be-logged service_role_key=role-secret '
            'Bearer bearer-secret'
        )

        def fail_initialization():
            try:
                raise error
            except Exception as cause:
                raise server.ServerlessInitializationError('database_connect') from cause

        index._INITIALIZED = False
        output = io.StringIO()
        with patch.object(index, 'initialize_serverless', side_effect=fail_initialization):
            with patch('sys.stderr', output):
                with self.assertRaisesRegex(RuntimeError, 'initialization failed'):
                    index._ensure_initialized()
        logged = output.getvalue()
        self.assertIn('OperationalError', logged)
        self.assertIn('stage=database_connect', logged)
        self.assertIn('sqlstate=08001', logged)
        self.assertIn('connection timed out', logged)
        self.assertNotIn('must-not-be-logged', logged)
        self.assertNotIn('uri-secret', logged)
        self.assertNotIn('owner:uri-secret', logged)
        self.assertNotIn('role-secret', logged)
        self.assertNotIn('bearer-secret', logged)
        self.assertNotIn('password=must-not-be-logged', logged)
        self.assertNotIn('postgresql://', logged)
        self.assertFalse(index._INITIALIZED)

    def test_failed_initialization_can_be_retried(self):
        index._INITIALIZED = False
        with patch.object(
            index, 'initialize_serverless',
            side_effect=(RuntimeError('temporary failure'), None),
        ) as initialize:
            with patch('sys.stderr', io.StringIO()):
                with self.assertRaises(RuntimeError):
                    index._ensure_initialized()
            index._ensure_initialized()
        self.assertEqual(initialize.call_count, 2)
        self.assertTrue(index._INITIALIZED)


if __name__ == '__main__':
    unittest.main()
