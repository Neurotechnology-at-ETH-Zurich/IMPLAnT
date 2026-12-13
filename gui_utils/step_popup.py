"""Step-instruction popups that don't block.

The step boxes (Trajectory Planning's "Step 1: Bregma and Lambda" etc.,
the Intraoperative tab's instructions) pop up on their own as a session
starts or a step changes. They used to be modal (QMessageBox.exec()), so
loading stopped until the user clicked OK. Now they're shown modeless:
the window keeps loading and stays usable behind them, and a new step's
box replaces the previous one instead of stacking up. The "?" buttons
show the same boxes on demand.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox

_open = {}   # id(parent) -> the box currently shown for that window


def show(parent, title, steps):
    """Show numbered steps in a modeless box over parent, replacing the
    previous one. Returns the box."""
    text = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
    old = _open.pop(id(parent), None)
    if old is not None:
        try:
            old.close()
        except RuntimeError:   # already deleted
            pass
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton("OK", QMessageBox.AcceptRole)
    box.setWindowModality(Qt.NonModal)
    box.setAttribute(Qt.WA_DeleteOnClose)
    box.destroyed.connect(lambda *_: _open.pop(id(parent), None) if _open.get(id(parent)) is box else None)
    _open[id(parent)] = box
    box.show()
    return box


def current(parent):
    return _open.get(id(parent))
