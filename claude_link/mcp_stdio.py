# This Python file uses the following encoding: utf-8
"""MCP server (stdio) that Claude Desktop / Claude Code starts; it forwards
each tool call to the running IMPLAnT (claude_link/server.py).

Run as a script with any Python 3.8+ (standard library only):

    python /path/to/IMPLAnT/claude_link/mcp_stdio.py

Implements the tools part of the Model Context Protocol: initialize,
tools/list, tools/call, ping. Messages are newline-delimited JSON-RPC 2.0
on stdin/stdout; anything else goes to stderr (Claude's MCP log).
"""
import json
import os
import socket
import sys

if __package__ in (None, ''):
    # started as a script: make `claude_link` importable from the repo
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from claude_link import protocol                       # noqa: E402
from claude_link.tool_specs import TOOLS, TOOL_NAMES, SERVER_INSTRUCTIONS  # noqa: E402

SERVER_NAME = 'implant'
SERVER_VERSION = '0.1.0'
SUPPORTED_VERSIONS = ('2025-06-18', '2025-03-26', '2024-11-05')
CALL_TIMEOUT_S = 120

NOT_RUNNING = (
    "IMPLAnT isn't reachable. Ask the user to start IMPLAnT and turn on "
    "File > Allow Claude to Control IMPLAnT, then try again.")


def log(*args):
    print('[implant-mcp]', *args, file=sys.stderr, flush=True)


def call_app(tool, args, connection=None):
    """One request to the running IMPLAnT. Returns (ok, content|error)."""
    conn = connection or protocol.read_connection()
    if conn is None:
        return False, NOT_RUNNING
    try:
        with socket.create_connection(('127.0.0.1', conn['port']), timeout=5) as s:
            s.settimeout(CALL_TIMEOUT_S)
            s.sendall(protocol.encode({'token': conn['token'], 'tool': tool, 'args': args or {}}))
            buf = b''
            while not buf.endswith(b'\n'):
                chunk = s.recv(1 << 20)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > protocol.MAX_LINE_BYTES:
                    return False, "IMPLAnT's reply was too large."
    except (ConnectionRefusedError, FileNotFoundError):
        return False, NOT_RUNNING
    except socket.timeout:
        return False, f"IMPLAnT didn't answer within {CALL_TIMEOUT_S} s (it may be busy)."
    except OSError as exc:
        return False, f"{NOT_RUNNING} ({exc})"
    if not buf:
        return False, "IMPLAnT closed the connection without answering."
    reply = protocol.decode(buf.strip())
    if reply.get('ok'):
        return True, reply.get('content', [])
    return False, reply.get('error', 'unknown error')


def handle(msg, call=call_app):
    """One JSON-RPC message -> the response dict, or None (notifications)."""
    method = msg.get('method')
    msg_id = msg.get('id')
    params = msg.get('params') or {}
    if msg_id is None:
        return None   # notification (notifications/initialized, cancelled, ...)

    def result(r):
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': r}

    if method == 'initialize':
        asked = params.get('protocolVersion')
        version = asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
        return result({
            'protocolVersion': version,
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': {'name': SERVER_NAME, 'version': SERVER_VERSION},
            'instructions': SERVER_INSTRUCTIONS,
        })
    if method == 'ping':
        return result({})
    if method == 'tools/list':
        return result({'tools': TOOLS})
    if method == 'tools/call':
        name = params.get('name')
        if name not in TOOL_NAMES:
            return {'jsonrpc': '2.0', 'id': msg_id,
                    'error': {'code': -32602, 'message': f"Unknown tool: {name}"}}
        ok, payload = call(name, params.get('arguments') or {})
        if ok:
            return result({'content': payload, 'isError': False})
        return result({'content': [protocol.text(payload)], 'isError': True})
    return {'jsonrpc': '2.0', 'id': msg_id,
            'error': {'code': -32601, 'message': f"Method not found: {method}"}}


def main(stdin=sys.stdin, stdout=sys.stdout):
    log('started; connection file', protocol.CONNECTION_FILE)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            stdout.write(json.dumps({'jsonrpc': '2.0', 'id': None,
                                     'error': {'code': -32700, 'message': 'Parse error'}}) + '\n')
            stdout.flush()
            continue
        try:
            response = handle(msg)
        except Exception as exc:   # never let one bad call end the server
            log('error handling', msg.get('method'), repr(exc))
            response = {'jsonrpc': '2.0', 'id': msg.get('id'),
                        'error': {'code': -32603, 'message': str(exc)}}
        if response is not None:
            stdout.write(json.dumps(response) + '\n')
            stdout.flush()


if __name__ == '__main__':
    main()
