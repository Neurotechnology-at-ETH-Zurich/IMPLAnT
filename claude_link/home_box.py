# This Python file uses the following encoding: utf-8
"""Home page box: "Control IMPLAnT from Claude" -- the on/off switch (same
setting as File > Allow Claude to Control IMPLAnT) and a Setup
Instructions dialog for setting up Claude Code / Claude Desktop on this
computer, with the paths filled in and copy buttons. Setup itself is in
docs/claude_link.md.
"""
import json
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFrame, QGroupBox,
                               QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from gui_utils import theme

BRIDGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mcp_stdio.py')


def bridge_command():
    """(command, args) that start the bridge. From source: this Python runs
    mcp_stdio.py (it needs only the standard library). A packaged build has
    no Python: it ships the bridge as its own program, implant-mcp, next to
    the IMPLAnT executable (MRID_GUI.spec)."""
    if getattr(sys, 'frozen', False):
        name = 'implant-mcp.exe' if os.name == 'nt' else 'implant-mcp'
        return os.path.join(os.path.dirname(sys.executable), name), []
    return sys.executable, [BRIDGE]


def python_path():
    return bridge_command()[0]


def claude_code_command():
    command, args = bridge_command()
    return 'claude mcp add --scope user implant -- ' + ' '.join(f'"{p}"' for p in [command, *args])


def desktop_config_snippet():
    command, args = bridge_command()
    return json.dumps({'mcpServers': {'implant': {'command': command, 'args': args}}}, indent=2)


def desktop_config_path():
    if sys.platform == 'darwin':
        return '~/Library/Application Support/Claude/claude_desktop_config.json'
    if sys.platform.startswith('win'):
        return r'%APPDATA%\Claude\claude_desktop_config.json'
    return '~/.config/Claude/claude_desktop_config.json'


class SetupDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Control IMPLAnT from Claude: Setup")
        self.resize(920, 820)
        outer = QVBoxLayout(self)
        # content scrolls, so nothing overlaps on a small screen
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget(scroll)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        v = QVBoxLayout(content)
        v.setSpacing(10)

        def para(html_text):
            label = QLabel(html_text, content)
            label.setWordWrap(True)
            label.setTextFormat(Qt.RichText)
            label.setTextInteractionFlags(Qt.TextBrowserInteraction)
            label.setOpenExternalLinks(True)
            v.addWidget(label)
            return label

        def code_block(text, copy_label):
            box = QPlainTextEdit(text, content)
            box.setReadOnly(True)
            box.setObjectName('claudeSetupCode')
            box.setStyleSheet(f"font-family: Menlo, Consolas, monospace; font-size: 12pt; "
                              f"background: {theme.BG}; color: {theme.TEXT};")
            lines = max(text.count('\n') + 1, 2)   # a long command wraps
            box.setFixedHeight(box.fontMetrics().lineSpacing() * lines + 24)
            box.setLineWrapMode(QPlainTextEdit.WidgetWidth)
            v.addWidget(box)
            row = QHBoxLayout()
            row.addStretch(1)
            btn = QPushButton(copy_label, content)
            btn.clicked.connect(lambda: (QGuiApplication.clipboard().setText(text),
                                         btn.setText("Copied ✓")))
            row.addWidget(btn)
            v.addLayout(row)
            return box

        para("<p>Claude Desktop or Claude Code can see and drive this IMPLAnT window. "
             "You ask in plain words, e.g. <i>“start trajectory planning on the marmoset "
             "atlas and put the cursor 5 mm anterior of EBZ”</i>, and Claude uses IMPLAnT's "
             "tools while you watch the window update. Claude runs in its own app on your "
             "own Claude plan; IMPLAnT needs no account or key.</p>"
             "<p><b>1.</b> Tick <b>Allow Claude to control IMPLAnT</b> on the Home page "
             "(or File › Allow Claude to Control IMPLAnT). It stays on for later starts.</p>"
             "<p><b>2a. Claude Code</b>: run this once in a terminal:</p>")
        code_block(claude_code_command(), "Copy Command")
        para(f"<p><b>2b. Claude Desktop</b>: open Settings › Developer › Edit Config "
             f"(<code>{desktop_config_path()}</code>) and add this <code>implant</code> entry "
             "under <code>mcpServers</code> (merge it with any servers already there), "
             "then quit and reopen Claude Desktop:</p>")
        code_block(desktop_config_snippet(), "Copy Config")
        para("<p><b>3.</b> Ask Claude <i>“What is IMPLAnT showing?”</i>. It should answer "
             "from IMPLAnT's state.</p>"
             "<p><b>What Claude can do:</b> read what's on screen (page, loaded image, atlas, "
             "reference points, cursor and the region under it, open dialogs), reopen "
             "recent sessions, start trajectory planning on an atlas, switch pages, move "
             "the cursor, and take screenshots.</p>"
             "<p><b>What stays with you:</b> Claude's app asks before each tool call unless "
             "you allow it permanently, and IMPLAnT's own dialogs (Shank Setup, "
             "“Replace current session?”) are always yours to answer. "
             "<b>Screenshots send images of your data to Claude</b>: keep that tool on "
             "“ask” if your data shouldn't leave this computer.</p>"
             "<p>Only programs on this computer, running as you, can connect. "
             "Details: <code>docs/claude_link.md</code>.</p>")
        v.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Close, parent=self)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)


def build(mw):
    """The Home page box; returns the QGroupBox (added by HomePage)."""
    from claude_link import server
    ui = mw.ui
    box = QGroupBox("Control IMPLAnT from Claude", ui.tab_home)
    box.setObjectName('groupBox_claude')
    row = QHBoxLayout(box)
    row.setContentsMargins(18, 10, 18, 12)
    row.setSpacing(16)

    check = QCheckBox("Allow Claude to control IMPLAnT", box)
    check.setObjectName('checkBox_claudeLink')
    check.setChecked(server.start_if_remembered())
    check.setToolTip(server.MENU_TEXT + " (also in the File menu)")
    status = QLabel(box)
    status.setObjectName('label_claudeStatus')
    status.setWordWrap(True)
    setup = QPushButton("Setup Instructions…", box)
    setup.setObjectName('pushButton_claudeSetup')
    setup.setMinimumHeight(40)

    def show_status(on):
        if on:
            status.setText(f"<span style='color:{theme.GREEN};'>●</span> On: Claude Desktop "
                           "or Claude Code, once set up, can see and drive this window.")
        else:
            status.setText(f"<span style='color:{theme.TEXT_DIM};'>●</span> Off. Ask Claude to "
                           "plan, navigate or check your data here, after a one-time setup.")

    def toggled(on):
        server.set_enabled(on)
        show_status(server.get_server().running)

    check.toggled.connect(toggled)
    setup.clicked.connect(lambda: SetupDialog(mw).exec())
    row.addWidget(check)
    row.addWidget(status, 1)
    row.addWidget(setup)
    show_status(check.isChecked())

    ui.checkBox_claudeLink = check
    ui._claude_show_status = show_status
    return box
