"""
Простой WSGI-скрипт без использования Django.

Запускается через Gunicorn на localhost:8081 и выводит список
переданных GET и POST параметров.

Пример запуска:
    gunicorn -c gunicorn_simple.conf.py
или:
    gunicorn --bind 127.0.0.1:8081 --workers 2 simple_wsgi:application
"""

from email.parser import BytesParser
from email.policy import default as default_email_policy
import html
import json
from urllib.parse import parse_qsl


def _read_request_body(environ):
    raw_length = environ.get('CONTENT_LENGTH') or ''
    try:
        content_length = int(raw_length)
    except ValueError:
        content_length = 0
    if content_length <= 0:
        return b''
    wsgi_input = environ.get('wsgi.input')
    if wsgi_input is None:
        return b''
    return wsgi_input.read(content_length)


def _parse_multipart(raw_body, content_type):
    header_bytes = f'Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n'.encode('utf-8')
    msg = BytesParser(policy=default_email_policy).parsebytes(header_bytes + raw_body)
    params = []
    if not msg.is_multipart():
        return params
    for part in msg.iter_parts():
        field_name = part.get_param('name', header='content-disposition')
        if not field_name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b''
        if filename:
            params.append((field_name, f'<file: {filename}, {len(payload)} bytes>'))
        else:
            charset = part.get_content_charset() or 'utf-8'
            params.append((field_name, payload.decode(charset, errors='replace')))
    return params


def _parse_post_params(environ):
    method = (environ.get('REQUEST_METHOD') or 'GET').upper()
    raw_body = _read_request_body(environ)
    if method != 'POST' and not raw_body:
        return []
    if not raw_body:
        return []

    content_type = environ.get('CONTENT_TYPE') or ''
    media_type = content_type.split(';', 1)[0].strip().lower()

    if media_type == 'multipart/form-data':
        return _parse_multipart(raw_body, content_type)

    decoded = raw_body.decode('utf-8', errors='replace')
    if media_type == 'application/json':
        try:
            parsed = json.loads(decoded)
        except json.JSONDecodeError:
            return [('_raw_json', decoded)]
        if isinstance(parsed, dict):
            return [(str(k), json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)) for k, v in parsed.items()]
        return [('_json', json.dumps(parsed, ensure_ascii=False))]

    params = parse_qsl(decoded, keep_blank_values=True)
    if params:
        return params
    return [('_raw', decoded)]


def _render_params_list(items):
    if not items:
        return '<p><em>(нет параметров)</em></p>'
    rows = [
        f'<li><code>{html.escape(str(key))}</code> = <code>{html.escape(str(value))}</code></li>'
        for key, value in items
    ]
    return '<ul>\n' + '\n'.join(rows) + '\n</ul>'


def application(environ, start_response):
    """WSGI-приложение, выводящее GET и POST параметры запроса."""
    query_string = environ.get('QUERY_STRING') or ''
    get_params = parse_qsl(query_string, keep_blank_values=True)
    post_params = _parse_post_params(environ)
    method = html.escape((environ.get('REQUEST_METHOD') or 'GET').upper())
    path = html.escape(environ.get('PATH_INFO') or '/')

    body_html = f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Simple WSGI — GET и POST параметры</title>
</head>
<body>
    <h1>Простой WSGI-скрипт (без Django)</h1>
    <p>Метод: <strong>{method}</strong>, путь: <code>{path}</code></p>
    <h2>GET-параметры ({len(get_params)}):</h2>
    {_render_params_list(get_params)}
    <h2>POST-параметры ({len(post_params)}):</h2>
    {_render_params_list(post_params)}
</body>
</html>
"""
    response_bytes = body_html.encode('utf-8')
    headers = [
        ('Content-Type', 'text/html; charset=utf-8'),
        ('Content-Length', str(len(response_bytes))),
    ]
    start_response('200 OK', headers)
    return [response_bytes]
