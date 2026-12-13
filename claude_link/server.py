# This Python file uses the following encoding: utf-8
"""IMPLAnT's side of the Claude link: a QTcpServer on 127.0.0.1 that runs
tool calls (tools.py) for the MCP bridge (mcp_stdio.py).

- Off until the user ticks File > Allow Claude to Control IMPLAnT; the
  choice is remembered (QSettings) for the next start.
- Listens on 127.0.0.1 only, on a free port, and accepts a request only
  with the random token from the owner-only connection file
  (protocol.CONNECTION_FILE), rewritten at every start.
- QTcpServer delivers everything on the Qt main thread, so tools touch
  widgets/VTK directly; nothing runs on a worker thread here.

One server per process (all MainWindows share it); install(mw) adds the
menu item to each window, and add_actions calls it again after
restart_gui rebuilds a window's menus.
"""
import os

from PySide6.QtCore import QObject, QSettings
from PySide6.QtNetwork import QHostAddress, QTcpServer
from PySide6.QtWidgets import QApplication

from claude_link import protocol
from claude_link.tool_specs import TOOL_NAMES
from claude_link.tools import TOOL_HANDLERS, ToolError, current_window

_SETTINGS_KEY = 'claude_link/enabled'
MENU_TEXT = "Allow Claude to Control IMPLAnT"


def _settings():
    return QSettings("IMPLAnT", "IMPLAnT")


class LinkServer(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.server = None
        self.token = None
        self._buffers = {}

    @property
    def running(self):
        return self.server is not None and self.server.isListening()

    def start(self):
        if self.running:
            return True
        server = QTcpServer(self)
        if not server.listen(QHostAddress.LocalHost, 0):
            return False
        self.server = server
        self.token = protocol.new_token()
        server.newConnection.connect(self._on_connection)
        protocol.write_connection(server.serverPort(), self.token)
        return True

    def stop(self):
        if self.server is not None:
            self.server.close()
            self.server.deleteLater()
        self.server = None
        self.token = None
        protocol.remove_connection(os.getpid())

    # -- requests -----------------------------------------------------------

    def _on_connection(self):
        while self.server is not None and self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            self._buffers[sock] = b''
            sock.readyRead.connect(lambda s=sock: self._on_ready(s))
            sock.disconnected.connect(lambda s=sock: self._forget(s))

    def _forget(self, sock):
        self._buffers.pop(sock, None)
        sock.deleteLater()

    def _on_ready(self, sock):
        if sock not in self._buffers:
            return
        self._buffers[sock] += bytes(sock.readAll())
        buf = self._buffers[sock]
        if len(buf) > protocol.MAX_LINE_BYTES:
            self._reply(sock, {'ok': False, 'error': 'request too large'})
            return
        if b'\n' not in buf:
            return
        line = buf.split(b'\n', 1)[0]
        self._buffers[sock] = None   # one request per connection
        try:
            request = protocol.decode(line)
        except ValueError:
            self._reply(sock, {'ok': False, 'error': 'bad request'})
            return
        self._reply(sock, self.handle(request))

    def handle(self, request):
        if not self.token or request.get('token') != self.token:
            return {'ok': False, 'error': 'not authorised'}
        name = request.get('tool')
        if name not in TOOL_NAMES or name not in TOOL_HANDLERS:
            return {'ok': False, 'error': f'unknown tool {name!r}'}
        try:
            content = TOOL_HANDLERS[name](current_window(), request.get('args') or {})
        except ToolError as exc:
            return {'ok': False, 'error': str(exc)}
        except Exception as exc:
            return {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
        return {'ok': True, 'content': content}

    def _reply(self, sock, response):
        sock.write(protocol.encode(response))
        sock.flush()
        sock.disconnectFromHost()


_server = None


def get_server():
    global _server
    if _server is None:
        _server = LinkServer(QApplication.instance())
        QApplication.instance().aboutToQuit.connect(_server.stop)
    return _server


def set_enabled(enabled):
    server = get_server()
    ok = server.start() if enabled else (server.stop() or True)
    _settings().setValue(_SETTINGS_KEY, bool(enabled and ok))
    _sync_controls()
    return ok


def _sync_controls():
    """Every window's File-menu item and Home-page checkbox show the state."""
    running = get_server().running
    for mw in QApplication.topLevelWidgets():
        ui = getattr(mw, 'ui', None)
        for name in ('actionClaudeLink', 'checkBox_claudeLink'):
            control = getattr(ui, name, None)
            if control is None:
                continue
            try:
                control.blockSignals(True)
                control.setChecked(running)
                control.blockSignals(False)
            except RuntimeError:   # widget already deleted (restart_gui)
                continue
        show = getattr(ui, '_claude_show_status', None)
        if show is not None:
            try:
                show(running)
            except RuntimeError:
                pass


def start_if_remembered():
    """Turn the link on at start-up if the user left it on last time."""
    server = get_server()
    if not server.running and _settings().value(_SETTINGS_KEY, False, type=bool):
        server.start()
    return server.running


def install(mw):
    """File-menu toggle for this window; starts the server if the user
    left it on last time."""
    server = get_server()
    start_if_remembered()
    action = mw.register_menu_action(mw.ui.menuGUI, MENU_TEXT)
    action.setCheckable(True)
    action.setChecked(server.running)
    action.setToolTip("Lets Claude Desktop or Claude Code, set up with IMPLAnT's MCP "
                      "server (docs/claude_link.md), see and drive this window.")
    action.toggled.connect(set_enabled)
    mw.ui.actionClaudeLink = action
    return action
