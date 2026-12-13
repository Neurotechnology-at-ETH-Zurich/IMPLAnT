# This Python file uses the following encoding: utf-8
"""Show an atlas's own names for its two reference points in the UI.

Every planning step stores and reads the two points under bregma/lambda
names (attributes, spinboxes, registry keys). For rodent atlases that's what
they are; a primate atlas measures from ear-bar zero instead (see
mrid_utils/atlas_registry.py's "macaque_nmt" entry and reference_names()).
Rather than renaming ~500 identifiers, the visible text is substituted here:

    relabel(root_widget, ("EBZ", "AP ref"))     # primate atlas chosen
    relabel(root_widget, ("Bregma", "Lambda"))  # back to a rodent: restores

The text each widget had before the first substitution is kept on the widget
(a dynamic property), so switching atlases back and forth never compounds.
"""
import re

from PySide6 import QtWidgets

DEFAULT_NAMES = ("Bregma", "Lambda")

_PROPS = ('text', 'title', 'toolTip', 'placeholderText', 'windowTitle')
_PATTERN = re.compile(r'Bregma|bregma|BREGMA|Lambda|lambda|LAMBDA')


def substitute(text, names):
    """'Bregma-Lambda distance' -> 'EBZ-AP ref distance' for names
    ('EBZ', 'AP ref'). Case follows the original word; an all-caps name
    (EBZ) stays all caps."""
    first, second = names

    def repl(m):
        word = m.group(0)
        name = first if word.lower() == 'bregma' else second
        if word.isupper():
            return name.upper()
        # lower-case only plain words ('Bregma' -> 'bregma'); acronyms
        # and names like 'AP ref' keep their case
        if word[0].islower() and name[1:2].islower():
            return name[0].lower() + name[1:]
        return name
    return _PATTERN.sub(repl, text)


def _getter(widget, prop):
    if prop == 'title':
        return widget.title() if isinstance(widget, QtWidgets.QGroupBox) else None
    if prop == 'text':
        if isinstance(widget, (QtWidgets.QLabel, QtWidgets.QAbstractButton)):
            return widget.text()
        if isinstance(widget, QtWidgets.QLineEdit) and widget.isReadOnly():
            return widget.text()
        if isinstance(widget, (QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)) and widget.isReadOnly():
            return widget.toPlainText()
        return None
    if prop == 'placeholderText':
        return widget.placeholderText() if hasattr(widget, 'placeholderText') else None
    if prop == 'windowTitle':
        return widget.windowTitle() if widget.isWindow() else None
    return widget.toolTip()


def _setter(widget, prop, value):
    if prop == 'title':
        widget.setTitle(value)
    elif prop == 'text':
        if isinstance(widget, QtWidgets.QPlainTextEdit):
            widget.setPlainText(value)
        elif isinstance(widget, QtWidgets.QTextEdit):
            widget.setPlainText(value)
        else:
            widget.setText(value)
    elif prop == 'placeholderText':
        widget.setPlaceholderText(value)
    elif prop == 'windowTitle':
        widget.setWindowTitle(value)
    else:
        widget.setToolTip(value)


def relabel(root, names):
    """Substitute the reference-point names in root and every widget under
    it. names == DEFAULT_NAMES restores the original text."""
    names = tuple(names)
    widgets = [root] + root.findChildren(QtWidgets.QWidget)
    for w in widgets:
        for prop in _PROPS:
            key = f'_refnames_orig_{prop}'
            original = w.property(key)
            if original is None:
                current = _getter(w, prop)
                if not current or not _PATTERN.search(current):
                    continue
                if names == DEFAULT_NAMES:
                    continue
                w.setProperty(key, current)
                original = current
            new = original if names == DEFAULT_NAMES else substitute(original, names)
            if _getter(w, prop) != new:
                _setter(w, prop, new)


def trajectory_page(ui):
    """The main-window tab page that holds trajectory planning (the views,
    the bregma/lambda page and the right-hand controls) -- the part to
    relabel; the intraoperative tab keeps real bregma/lambda."""
    target = ui.stackedWidget_trajectoryplanning
    tabs = getattr(ui, 'tabWidget', None)
    if tabs is not None:
        for i in range(tabs.count()):
            page = tabs.widget(i)
            if page.isAncestorOf(target):
                return page
    return target
