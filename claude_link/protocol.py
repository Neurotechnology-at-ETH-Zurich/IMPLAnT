# This Python file uses the following encoding: utf-8
"""What IMPLAnT's link server and the MCP bridge share. Standard library only.

Connection file (~/.implant/claude_link.json, owner-only): written by the
running app while Claude control is on, removed when it's turned off or
the app quits.

    {"port": 51234, "token": "<random>", "pid": 4242}

Wire format: one JSON object per line, one request per connection.

    request  {"token": ..., "tool": "get_state", "args": {...}}
    response {"ok": true,  "content": [<MCP content items>]}
             {"ok": false, "error": "message"}
"""
import json
import os
import secrets

CONFIG_DIR = os.path.join(os.path.expanduser('~'), '.implant')
CONNECTION_FILE = os.path.join(CONFIG_DIR, 'claude_link.json')
MAX_LINE_BYTES = 64 * 1024 * 1024   # screenshots are a few MB at most


def new_token():
    return secrets.token_urlsafe(32)


def write_connection(port, token, pid=None, path=None):
    path = path or CONNECTION_FILE
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + '.tmp'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump({'port': int(port), 'token': token,
                   'pid': os.getpid() if pid is None else pid}, f)
    os.replace(tmp, path)


def read_connection(path=None):
    path = path or CONNECTION_FILE
    try:
        with open(path) as f:
            data = json.load(f)
        return data if {'port', 'token'} <= set(data) else None
    except (OSError, ValueError):
        return None


def remove_connection(pid=None, path=None):
    """Remove the file if it's ours (pid matches), so a second IMPLAnT
    quitting doesn't cut off the one Claude is talking to."""
    path = path or CONNECTION_FILE
    data = read_connection(path)
    if data is None:
        return
    if pid is None or data.get('pid') == pid:
        try:
            os.remove(path)
        except OSError:
            pass


def encode(obj):
    return (json.dumps(obj) + '\n').encode('utf-8')


def decode(line):
    return json.loads(line.decode('utf-8'))


def text(s):
    return {'type': 'text', 'text': str(s)}


def json_text(obj):
    return text(json.dumps(obj, indent=2, default=str))


def image_png(b64):
    return {'type': 'image', 'data': b64, 'mimeType': 'image/png'}
