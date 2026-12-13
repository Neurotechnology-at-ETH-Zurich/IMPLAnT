# This Python file uses the following encoding: utf-8
"""claude_link: the MCP bridge (stdio JSON-RPC), the shared protocol, and
the in-app server's request handling. No network: the server's handle()
is called directly, and the bridge gets a fake app call."""
import io
import json
import os
import stat

import pytest

from claude_link import protocol
from claude_link.tool_specs import TOOLS, TOOL_NAMES


def test_every_tool_has_a_handler_and_a_valid_schema():
    from claude_link.tools import TOOL_HANDLERS
    assert set(TOOL_NAMES) == set(TOOL_HANDLERS)
    assert len(TOOL_NAMES) == len(set(TOOL_NAMES))
    for t in TOOLS:
        assert t['description'] and t['inputSchema']['type'] == 'object'
        for req in t['inputSchema'].get('required', []):
            assert req in t['inputSchema']['properties']


def test_connection_file_round_trip_is_owner_only(tmp_path):
    path = str(tmp_path / 'sub' / 'link.json')
    protocol.write_connection(4321, 'tok', pid=99, path=path)
    assert protocol.read_connection(path) == {'port': 4321, 'token': 'tok', 'pid': 99}
    if os.name == 'posix':
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    protocol.remove_connection(pid=1, path=path)      # someone else's: kept
    assert os.path.exists(path)
    protocol.remove_connection(pid=99, path=path)
    assert protocol.read_connection(path) is None


def _bridge(lines, call):
    from claude_link import mcp_stdio
    out = io.StringIO()
    original = mcp_stdio.handle
    mcp_stdio.handle = lambda msg: original(msg, call=call)
    try:
        mcp_stdio.main(io.StringIO('\n'.join(json.dumps(l) for l in lines) + '\n'), out)
    finally:
        mcp_stdio.handle = original
    return [json.loads(l) for l in out.getvalue().splitlines()]


def test_bridge_speaks_mcp():
    calls = []

    def call(name, args):
        calls.append((name, args))
        if name == 'set_cursor':
            return False, "Out of range"
        return True, [protocol.text('{"page": "home"}')]

    out = _bridge([
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
         'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't'}}},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'},
        {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'get_state', 'arguments': {}}},
        {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'set_cursor', 'arguments': {'x': 1, 'y': 1, 'z': 1}}},
        {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/call', 'params': {'name': 'rm_rf', 'arguments': {}}},
        {'jsonrpc': '2.0', 'id': 6, 'method': 'resources/list'},
        {'jsonrpc': '2.0', 'id': 7, 'method': 'ping'},
    ], call)
    by_id = {r['id']: r for r in out}
    assert len(out) == 7                     # the notification gets no reply
    init = by_id[1]['result']
    assert init['protocolVersion'] == '2025-06-18' and 'tools' in init['capabilities']
    assert [t['name'] for t in by_id[2]['result']['tools']] == TOOL_NAMES
    assert by_id[3]['result'] == {'content': [protocol.text('{"page": "home"}')], 'isError': False}
    assert by_id[4]['result']['isError'] and 'Out of range' in by_id[4]['result']['content'][0]['text']
    assert by_id[5]['error']['code'] == -32602     # unknown tool never reaches the app
    assert by_id[6]['error']['code'] == -32601
    assert by_id[7]['result'] == {}
    assert calls == [('get_state', {}), ('set_cursor', {'x': 1, 'y': 1, 'z': 1})]


def test_bridge_unknown_protocol_version_falls_back():
    from claude_link import mcp_stdio
    r = mcp_stdio.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                          'params': {'protocolVersion': '1999-01-01'}})
    assert r['result']['protocolVersion'] == mcp_stdio.SUPPORTED_VERSIONS[0]


def test_bridge_reports_app_not_running(tmp_path):
    from claude_link import mcp_stdio
    ok, msg = mcp_stdio.call_app('get_state', {}, connection={'port': 9, 'token': 'x'})
    assert not ok and "isn't reachable" in msg


def test_server_checks_token_and_tool(qapp, monkeypatch, tmp_path):
    from claude_link import server, tools
    monkeypatch.setattr(protocol, 'CONNECTION_FILE', str(tmp_path / 'link.json'))
    s = server.LinkServer()
    s.token = 'secret'
    monkeypatch.setattr(server, 'current_window', lambda: 'MW')
    monkeypatch.setitem(server.TOOL_HANDLERS, 'get_state', lambda mw, a: [protocol.text(mw)])

    def failing(mw, a):
        raise tools.ToolError("nope")
    monkeypatch.setitem(server.TOOL_HANDLERS, 'set_cursor', failing)

    assert s.handle({'token': 'wrong', 'tool': 'get_state'}) == {'ok': False, 'error': 'not authorised'}
    assert s.handle({'token': 'secret', 'tool': 'shutdown'})['ok'] is False
    assert s.handle({'token': 'secret', 'tool': 'get_state'}) == {'ok': True, 'content': [protocol.text('MW')]}
    assert s.handle({'token': 'secret', 'tool': 'set_cursor', 'args': {}}) == {'ok': False, 'error': 'nope'}


def test_menu_toggle_starts_and_stops_server(mw, monkeypatch, tmp_path):
    from claude_link import server
    path = str(tmp_path / 'link.json')
    monkeypatch.setattr(protocol, 'CONNECTION_FILE', path)
    settings = {}
    monkeypatch.setattr(server, '_settings', lambda: type('S', (), {
        'setValue': lambda self, k, v: settings.__setitem__(k, v),
        'value': lambda self, k, d=None, type=None: settings.get(k, d)})())
    action = mw.ui.actionClaudeLink
    assert action.isCheckable() and action.text() == server.MENU_TEXT
    action.setChecked(True)
    try:
        conn = protocol.read_connection(path)
        assert server.get_server().running and conn['port'] > 0 and conn['token']
        reply = server.get_server().handle({'token': conn['token'], 'tool': 'get_state'})
        state = json.loads(reply['content'][0]['text'])
        assert state['page'] in ('home', None) and state['dialogs'] == []
    finally:
        action.setChecked(False)
    assert not server.get_server().running and protocol.read_connection(path) is None
    assert settings[server._SETTINGS_KEY] is False


def test_home_page_box_mirrors_menu_item(mw, monkeypatch, tmp_path):
    """Home page 'Control IMPLAnT from Claude' box: its checkbox and the
    File-menu item are one setting; the setup text names this bridge."""
    from claude_link import server, home_box
    monkeypatch.setattr(protocol, 'CONNECTION_FILE', str(tmp_path / 'link.json'))
    settings = {}
    monkeypatch.setattr(server, '_settings', lambda: type('S', (), {
        'setValue': lambda self, k, v: settings.__setitem__(k, v),
        'value': lambda self, k, d=None, type=None: settings.get(k, d)})())
    check, action = mw.ui.checkBox_claudeLink, mw.ui.actionClaudeLink
    assert mw.ui.tab_home.findChild(type(check), 'checkBox_claudeLink') is check
    check.setChecked(True)
    try:
        assert server.get_server().running and action.isChecked()
        assert 'On' in mw.ui.tab_home.findChild(home_box.QLabel, 'label_claudeStatus').text()
    finally:
        action.setChecked(False)
    assert not server.get_server().running and not check.isChecked()
    assert home_box.BRIDGE.endswith('mcp_stdio.py') and home_box.BRIDGE in home_box.claude_code_command()
    assert json.loads(home_box.desktop_config_snippet())['mcpServers']['implant']['args'] == [home_box.BRIDGE]
    dlg = home_box.SetupDialog(mw)
    assert dlg.windowTitle().startswith("Control IMPLAnT from Claude")
    dlg.deleteLater()
