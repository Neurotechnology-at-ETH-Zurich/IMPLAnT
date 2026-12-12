# This Python file uses the following encoding: utf-8
"""
Trajectory Planning and Post-op Electrode Localization each keep their own
session, in their own process.

Both use the main viewer page, and MainWindow holds one MRI workflow
(mw.LoadMRI) at a time, so in one process the second session would close
the first. Instead, when you click one of the two while this window holds
the other, the work moves to a second IMPLAnT process (the "peer"):

    this window (trajectory open) --click Localization--> peer window
    peer window (localization open) --click Trajectory--> this window

The window you switch to takes the same position and size, and the one
you leave hides, so it looks like changing tabs. Nothing is reloaded: each
process keeps its own data in memory, and a long task in one doesn't freeze
the other. The peer is started the first time it's needed (QProcess,
startDetached) and reused afterwards.

The two processes talk over a QLocalServer each, one JSON message per line:
  hello  {from, owns}     -- a new peer announcing itself
  owns   {owns}           -- which of the two processes a window now holds
  show   {process, geometry, state, ask, peer_closed}
                          -- take over the screen and go to that process
Closing a window shows its hidden peer again, so a session is never left
running in a window you can't see.
"""
import json
import os
import sys

from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

VIEWER_PROCESSES = ('trajectory', 'localization')
_OTHER = {'trajectory': 'localization', 'localization': 'trajectory'}


def _command_line():
    """How to start another instance of this app."""
    if getattr(sys, 'frozen', False):
        return sys.executable, []
    return sys.executable, [os.path.abspath(sys.argv[0])]


def _arg(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


class PeerLink(QObject):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.peer_name = None   # the peer's server name, once known
        self.peer_owns = None   # 'trajectory' / 'localization' / None
        self._hide_when_peer_arrives = False
        self.server = QLocalServer(self)
        name = f"implant-peer-{os.getpid()}-{id(self):x}"
        QLocalServer.removeServer(name)
        self.server.listen(name)
        self.server.newConnection.connect(self._on_connection)
        for kind in ('mri', 'trajectory'):
            mw.register_session_loaded_callback(kind, lambda *_: self._announce())

    # -- state ------------------------------------------------------------

    @property
    def nav(self):
        return self.mw.process_nav

    def owns(self):
        for key in VIEWER_PROCESSES:
            if self.nav.is_loaded(key):
                return key
        return None

    def should_switch(self, key):
        """Clicking `key` here should go to the peer window."""
        if key not in VIEWER_PROCESSES:
            return False
        if self.peer_name is not None and self.peer_owns == key:
            return True
        mine = self.owns()
        return mine is not None and mine != key

    # -- messages ---------------------------------------------------------

    def _send(self, msg):
        if self.peer_name is None:
            return False
        sock = QLocalSocket()
        sock.connectToServer(self.peer_name)
        if not sock.waitForConnected(1000):
            return False
        sock.write((json.dumps(msg) + "\n").encode())
        sock.waitForBytesWritten(1000)
        sock.disconnectFromServer()
        return True

    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            # the sender writes one message and disconnects at once, so the
            # data can be here before readyRead is connected: read now too
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: (self._read(s), s.deleteLater()))
            self._read(sock)

    def _read(self, sock):
        while sock.canReadLine():
            try:
                msg = json.loads(bytes(sock.readLine()).decode())
            except ValueError:
                continue
            self._handle(msg)

    def _handle(self, msg):
        cmd = msg.get('cmd')
        if cmd == 'hello':
            self.peer_name = msg.get('from')
            self.peer_owns = msg.get('owns')
            if self._hide_when_peer_arrives:
                self._hide_when_peer_arrives = False
                self.mw.hide()
        elif cmd == 'owns':
            self.peer_owns = msg.get('owns')
        elif cmd == 'show':
            if msg.get('peer_closed'):
                self.peer_name = None
                self.peer_owns = None
            self._take_screen(msg)

    def _announce(self):
        self._send({'cmd': 'owns', 'owns': self.owns()})

    def _geometry(self):
        g = self.mw.geometry()
        state = ('full' if self.mw.isFullScreen()
                 else 'max' if self.mw.isMaximized() else 'normal')
        return [g.x(), g.y(), g.width(), g.height()], state

    def _take_screen(self, msg):
        mw = self.mw
        geometry = msg.get('geometry')
        if geometry:
            mw.setGeometry(*geometry)
        state = msg.get('state')
        if state == 'full':
            mw.showFullScreen()
        elif state == 'max':
            mw.showMaximized()
        else:
            mw.showNormal()
        mw.raise_()
        mw.activateWindow()
        key = msg.get('process')
        if key in VIEWER_PROCESSES:
            self.nav._browsing = key
            self.nav.go_to(key)
            self.nav.refresh()
            if msg.get('ask'):
                # after this message is handled (and the other window has
                # hidden), not inside it: the popup runs its own event loop
                QTimer.singleShot(0, lambda: self.nav._on_clicked(key, via_peer=True))

    # -- switching --------------------------------------------------------

    def switch_to_peer(self, key):
        """Hand the screen to the peer window, on `key`'s page. Starts the
        peer first if there isn't one. False if that failed."""
        geometry, state = self._geometry()
        # the peer already holding `key` just shows it; otherwise it asks
        # (new or recent session), as a click here would
        ask = self.peer_owns != key
        msg = {'cmd': 'show', 'process': key, 'geometry': geometry,
               'state': state, 'ask': ask}
        if self._send(msg):
            self.mw.hide()
            return True
        self.peer_name = None
        self.peer_owns = None
        program, args = _command_line()
        args = args + ['--peer', self.server.serverName(), '--process', key,
                       '--geometry', ",".join(str(v) for v in geometry),
                       '--window-state', state]
        started, _pid = QProcess.startDetached(program, args, os.getcwd())
        if started:
            # hide once the new window is up, not before (no blank gap)
            self._hide_when_peer_arrives = True
        return started

    def on_close(self):
        """This window is closing: show the hidden peer again."""
        if self.peer_name is None:
            return
        geometry, state = self._geometry()
        self._send({'cmd': 'show', 'process': None, 'geometry': geometry,
                    'state': state, 'peer_closed': True})


def start(mw, argv):
    """Create mw's link and show mw: normally, or, when started as a peer
    (--peer), at the other window's place on the requested process."""
    mw.peer_link = link = PeerLink(mw)
    peer = _arg(argv, '--peer')
    if peer is None:
        mw.show()
        return link
    link.peer_name = peer
    link.peer_owns = _OTHER.get(_arg(argv, '--process'))
    geometry = _arg(argv, '--geometry')
    msg = {'process': _arg(argv, '--process'), 'ask': True,
           'state': _arg(argv, '--window-state') or 'normal',
           'geometry': [int(v) for v in geometry.split(',')] if geometry else None}
    link._take_screen(msg)
    link._send({'cmd': 'hello', 'from': link.server.serverName(), 'owns': link.owns()})
    return link
