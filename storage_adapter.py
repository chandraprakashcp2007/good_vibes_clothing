import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen


MAX_IMAGE_BYTES = 3_000_000
IMAGE_TYPES = {
    '.jpg': 'image/jpeg',
    '.png': 'image/png',
    '.webp': 'image/webp',
}
BUCKETS = {
    'product-images': True,
    'payment-proofs': False,
}


class StorageError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _configuration():
    url = os.environ.get('SUPABASE_URL', '').rstrip('/')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '')
    if not url and not key:
        return None
    if not url or not key:
        raise StorageError('Supabase Storage configuration is incomplete')
    parsed = urlsplit(url)
    if parsed.scheme not in ('https', 'http') or not parsed.netloc or parsed.path or parsed.query or parsed.fragment:
        raise StorageError('SUPABASE_URL must be a valid project URL')
    if os.environ.get('VERCEL_ENV') in ('preview', 'production') and parsed.scheme != 'https':
        raise StorageError('Supabase Storage requires HTTPS on Vercel')
    return url, key


def is_configured():
    return _configuration() is not None


def _bucket(bucket):
    if bucket not in BUCKETS:
        raise StorageError('Unsupported Storage bucket')
    return bucket


def _key(key):
    if (
        not isinstance(key, str)
        or not key
        or len(key) > 512
        or key.startswith('/')
        or '\\' in key
        or any(part in ('', '.', '..') for part in key.split('/'))
        or not re.fullmatch(r'[A-Za-z0-9._/-]+', key)
    ):
        raise StorageError('Invalid Storage object key')
    return quote(key, safe='/')


def _request(method, path, body=None, content_type=None, extra_headers=None):
    config = _configuration()
    if config is None:
        raise StorageError('Supabase Storage is not configured')
    base_url, service_key = config
    headers = {
        'Authorization': 'Bearer ' + service_key,
        'apikey': service_key,
    }
    if content_type:
        headers['Content-Type'] = content_type
    if extra_headers:
        headers.update(extra_headers)
    request = Request(
        base_url + '/storage/v1/' + path,
        data=body,
        headers=headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=20) as response:
            data = response.read()
            return data, dict(response.headers.items())
    except HTTPError as exc:
        raise StorageError('Supabase Storage request failed', exc.code) from None
    except (URLError, TimeoutError, OSError):
        raise StorageError('Supabase Storage is unavailable') from None


def _json_request(method, path, value=None):
    body = None if value is None else json.dumps(value, separators=(',', ':')).encode()
    raw, _ = _request(method, path, body, 'application/json' if body is not None else None)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise StorageError('Supabase Storage returned an invalid response') from None


def ensure_bucket(bucket, public, create=False):
    bucket = _bucket(bucket)
    if BUCKETS[bucket] is not public:
        raise StorageError('Storage bucket visibility does not match the required configuration')
    try:
        details = _json_request('GET', 'bucket/' + bucket)
    except StorageError as exc:
        if not create or exc.status not in (400, 404):
            raise
        # Storage API versions may report a missing bucket as either 400 or 404.
        # Confirm absence from the bucket list before creating anything.
        buckets = _json_request('GET', 'bucket')
        if not isinstance(buckets, list):
            raise StorageError('Supabase Storage returned an invalid bucket list')
        details = next(
            (item for item in buckets if isinstance(item, dict) and item.get('id') == bucket),
            None,
        )
        if details is None:
            _json_request('POST', 'bucket', {'id': bucket, 'name': bucket, 'public': public})
            details = _json_request('GET', 'bucket/' + bucket)
    if not isinstance(details, dict) or details.get('public') is not public:
        raise StorageError('Storage bucket visibility does not match the required configuration')
    return details


def upload_object(bucket, key, data, mime, upsert=False):
    bucket = _bucket(bucket)
    encoded_key = _key(key)
    if not isinstance(data, bytes) or not data or len(data) > MAX_IMAGE_BYTES:
        raise StorageError('Image size is outside the allowed limit')
    if mime not in IMAGE_TYPES.values():
        raise StorageError('Unsupported image MIME type')
    extension = os.path.splitext(key)[1].lower()
    if IMAGE_TYPES.get(extension) != mime:
        raise StorageError('Image extension and MIME type do not match')
    _request(
        'POST',
        'object/%s/%s' % (bucket, encoded_key),
        data,
        mime,
        {'x-upsert': 'true' if upsert else 'false', 'cache-control': '3600'},
    )


def read_object(bucket, key):
    bucket = _bucket(bucket)
    raw, _ = _request('GET', 'object/%s/%s' % (bucket, _key(key)))
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise StorageError('Stored image is missing or exceeds the allowed size')
    return raw


def object_exists(bucket, key):
    bucket = _bucket(bucket)
    try:
        _request('HEAD', 'object/%s/%s' % (bucket, _key(key)))
        return True
    except StorageError as exc:
        if exc.status == 404:
            return False
        raise


def delete_object(bucket, key):
    bucket = _bucket(bucket)
    _key(key)
    _json_request('DELETE', 'object/' + bucket, {'prefixes': [key]})
