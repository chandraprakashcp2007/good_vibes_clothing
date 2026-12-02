import io
import re
import sys
import threading
from urllib.parse import quote

from server import H, initialize_serverless


_INITIALIZED = False
_INITIALIZATION_LOCK = threading.Lock()
_MAX_REQUEST_BYTES = 4_500_000


def _safe_error_message(message):
    message = str(message)
    message = re.sub(
        r'(?i)\b(?:postgres(?:ql)?|postgresql\+psycopg)://[^\s\'"<>]+',
        '<redacted-database-url>',
        message,
    )
    message = re.sub(
        r'(?i)\b(password|passwd|passfile|user|username|service[_-]?role[_-]?key|'
        r'api[_-]?key|apikey|token|secret|authorization)\s*[:=]\s*'
        r'(?:"[^"]*"|\'[^\']*\'|[^\s,;]+)',
        r'\1=<redacted>',
        message,
    )
    message = re.sub(r'(?i)\bBearer\s+\S+', 'Bearer <redacted>', message)
    message = re.sub(r'\beyJ[A-Za-z0-9._-]{20,}\b', '<redacted-token>', message)
    message = re.sub(r'[\r\n\t]+', ' ', message)
    return message[:500]


def _initialization_diagnostic(exc):
    chain = []
    current = exc
    root = exc
    sqlstate = None
    error_number = None
    seen = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(type(current).__name__)
        root = current
        code = getattr(current, 'sqlstate', None)
        if sqlstate is None and isinstance(code, str) and re.fullmatch(r'[0-9A-Z]{5}', code):
            sqlstate = code
        number = getattr(current, 'errno', None)
        if error_number is None and isinstance(number, int) and not isinstance(number, bool):
            error_number = number
        current = current.__cause__ or current.__context__
    stage = getattr(exc, 'stage', 'unknown')
    return (
        'stage=%s exceptions=%s sqlstate=%s errno=%s message=%s'
        % (stage, '>'.join(chain) or 'Exception', sqlstate or 'none',
           str(error_number) if error_number is not None else 'none',
           _safe_error_message(root))
    )


class _MemoryOutput(io.BytesIO):
    def close(self):
        self.flush()


class _MemoryRequest:
    def __init__(self, request):
        self._input = io.BytesIO(request)
        self.output = _MemoryOutput()

    def makefile(self, mode, buffering=-1):
        return self._input if mode.startswith('r') else self.output

    def sendall(self, data):
        self.output.write(data)


class _ServerContext:
    server_name = 'vercel'
    server_port = 443


def _ensure_initialized():
    global _INITIALIZED
    if _INITIALIZED:
        return
    with _INITIALIZATION_LOCK:
        if _INITIALIZED:
            return
        try:
            initialize_serverless()
        except Exception as exc:
            diagnostic = _initialization_diagnostic(exc)
            root = exc
            while root.__cause__ is not None:
                root = root.__cause__
            sys.stderr.write(
                'GOOD VIBES serverless initialization failed: %s %s\n'
                % (type(root).__name__, diagnostic)
            )
            raise RuntimeError('GOOD VIBES serverless initialization failed') from None
        _INITIALIZED = True


class _RequestHandler(H):
    def __init__(self, request, client_address, server):
        _ensure_initialized()
        super().__init__(request, client_address, server)


def _request_bytes(environ):
    method = environ.get('REQUEST_METHOD', 'GET')
    if not method.isascii() or not method.isalpha():
        raise ValueError('invalid request method')
    path = environ.get('RAW_URI') or environ.get('REQUEST_URI')
    if not path:
        path = quote(environ.get('PATH_INFO', '/'), safe="/%:@!$&'()*+,;=-._~")
        query = environ.get('QUERY_STRING', '')
        if query:
            path += '?' + query
    if any(char in path for char in ('\r', '\n', ' ')):
        raise ValueError('invalid request target')
    length = int(environ.get('CONTENT_LENGTH') or 0)
    if length < 0 or length > _MAX_REQUEST_BYTES:
        raise OverflowError('request body exceeds the allowed size')
    body = environ['wsgi.input'].read(length) if length else b''
    if len(body) != length:
        raise ValueError('incomplete request body')

    headers = []
    host = environ.get('HTTP_HOST') or environ.get('SERVER_NAME', 'localhost')
    headers.append(('Host', host))
    for key, value in environ.items():
        if key.startswith('HTTP_') and key not in ('HTTP_HOST', 'HTTP_CONTENT_LENGTH', 'HTTP_CONTENT_TYPE'):
            name = key[5:].replace('_', '-').title()
            headers.append((name, str(value)))
    content_type = environ.get('CONTENT_TYPE')
    if content_type:
        headers.append(('Content-Type', str(content_type)))
    headers.append(('Content-Length', str(length)))

    lines = ['%s %s HTTP/1.0' % (method, path)]
    for name, value in headers:
        if '\r' in name or '\n' in name or '\r' in value or '\n' in value:
            raise ValueError('invalid request header')
        lines.append('%s: %s' % (name, value))
    return ('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1') + body


def handler(environ, start_response):
    """WSGI bridge for Vercel's local runtime; dispatches through the existing HTTP handler."""
    try:
        request = _MemoryRequest(_request_bytes(environ))
    except OverflowError:
        start_response('413 Payload Too Large', [('Content-Type', 'text/plain; charset=utf-8')])
        return [b'Request too large']
    except (UnicodeEncodeError, ValueError, TypeError):
        start_response('400 Bad Request', [('Content-Type', 'text/plain; charset=utf-8')])
        return [b'Bad request']

    remote_addr = environ.get('REMOTE_ADDR', '127.0.0.1')
    _RequestHandler(request, (remote_addr, 0), _ServerContext())
    response = request.output.getvalue()
    head, separator, body = response.partition(b'\r\n\r\n')
    if not separator:
        raise RuntimeError('GOOD VIBES HTTP handler returned an invalid response')
    status_line, *raw_headers = head.decode('latin-1').split('\r\n')
    status_parts = status_line.split(' ', 2)
    if len(status_parts) < 2:
        raise RuntimeError('GOOD VIBES HTTP handler returned an invalid status')
    status = status_parts[1] + (' ' + status_parts[2] if len(status_parts) == 3 else '')
    headers = []
    for line in raw_headers:
        if ':' not in line:
            raise RuntimeError('GOOD VIBES HTTP handler returned an invalid header')
        name, value = line.split(':', 1)
        if name.strip().lower() in ('date', 'server'):
            continue
        headers.append((name.strip(), value.strip()))
    start_response(status, headers)
    return [body]


app = handler
