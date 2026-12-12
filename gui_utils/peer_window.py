# This Python file uses the following encoding: utf-8
"""
Trajectory Planning and Post-op Electrode Localization each keep their own
session, side by side in this one app.

Both use the main viewer page, and a MainWindow holds one MRI workflow
(mw.LoadMRI) at a time, so in one window the second session would close
the first. Instead each of the two gets its own MainWindow ("peer"), in
this same process:

    window A (trajectory open) --click Localization--> window B
    window B (localization open) --click Trajectory--> window A

The window you switch to takes the same position, size and full-screen /
maximised state, and the one you leave hides, so to the user it is one
window changing tabs. Nothing is reloaded: each window keeps its own data
in memory. Window B is created the first time it's needed and reused
afterwards. Closing the window quits the app (MainWindow.closeEvent), so a
session is never left running in a window you can't see.

(This used to start a second IMPLAnT process for B, which showed up as a
second app instance -- second Dock icon, its own start-up -- on every
first switch.)
"""
from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication

VIEWER_PROCESSES = ('trajectory', 'localization')


class PeerLink(QObject):
    def __init__(self, mw, factory=None):
        super().__init__(mw)
        self.mw = mw
        self.peer = None  # the other MainWindow, once created
        # how to make the peer window (a MainWindow like this one)
        self._factory = factory or (lambda: type(mw)())

    # -- state ------------------------------------------------------------

    @property
    def nav(self):
        return self.mw.process_nav

    def owns(self):
        """Which of the two viewer processes this window holds, if any."""
        for key in VIEWER_PROCESSES:
            if self.nav.is_loaded(key):
                return key
        return None

    @property
    def peer_owns(self):
        if self.peer is None:
            return None
        return self.peer.peer_link.owns()

    def should_switch(self, key):
        """Clicking `key` here should go to the peer window."""
        if key not in VIEWER_PROCESSES:
            return False
        if self.peer is not None and self.peer_owns == key:
            return True
        mine = self.owns()
        return mine is not None and mine != key

    # -- switching --------------------------------------------------------

    def _geometry(self):
        g = self.mw.geometry()
        state = ('full' if self.mw.isFullScreen()
                 else 'max' if self.mw.isMaximized() else 'normal')
        return [g.x(), g.y(), g.width(), g.height()], state

    def _take_screen(self, geometry, state, key, ask):
        mw = self.mw
        if geometry:
            mw.setGeometry(*geometry)
        if state == 'full':
            mw.showFullScreen()
        elif state == 'max':
            mw.showMaximized()
        else:
            mw.showNormal()
        mw.raise_()
        mw.activateWindow()
        if key in VIEWER_PROCESSES:
            self.nav._browsing = key
            self.nav.go_to(key)
            self.nav.refresh()
            if ask:
                # after the switch has finished (the other window hidden),
                # not inside it: the popup runs its own event loop
                QTimer.singleShot(0, lambda: self.nav._on_clicked(key, via_peer=True))

    def _make_peer(self):
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            peer = self._factory()
        finally:
            QApplication.restoreOverrideCursor()
        link = getattr(peer, 'peer_link', None) or PeerLink(peer, self._factory)
        peer.peer_link = link
        link.peer, self.peer = self.mw, peer
        return peer

    def switch_to_peer(self, key):
        """Hand the screen to the peer window, on `key`'s page (creating
        the peer window the first time). False if that failed."""
        geometry, state = self._geometry()
        peer = self.peer
        if peer is None:
            try:
                peer = self._make_peer()
            except Exception:
                import traceback
                traceback.print_exc()
                return False
        # the peer already holding `key` just shows it; otherwise it asks
        # (new or recent session), as a click here would
        ask = peer.peer_link.owns() != key
        # show the new one before hiding this one: no blank gap
        peer.peer_link._take_screen(geometry, state, key, ask)
        self.mw.hide()
        return True

    def on_close(self):
        """Kept for MainWindow.closeEvent: closing quits the whole app (both
        windows), so there is nothing to hand over."""


def start(mw, argv=None):
    """Create mw's link and show mw."""
    mw.peer_link = link = PeerLink(mw)
    mw.show()
    return link
