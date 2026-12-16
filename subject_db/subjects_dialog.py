# This Python file uses the following encoding: utf-8
"""'Subjects & Sessions…': browse the subject database (subject_db/db.py).

Left: subjects (search, filter by experiment type, add). Right, for the
selected subject:
- Details: species/strain/sex/notes and the experiment types it's in.
- Sessions: what was opened for it; Resume reopens one exactly as the app's
  own "Open Recent Session…" does (MainWindow._restore_session_entry).
- Operations: what IMPLAnT ran on its data, with status and timing; a
  saved trajectory plan's numbers are in its details.
- Files: where its data is. Add files that aren't in the sub-<id>/ses-<x>
  layout ("this is A1's histology"), locate a moved one, show in folder.
Toolbar: scan a data folder for sub-*/ses-* subjects; data roots (relink a
moved drive in one go).
"""
import json
import os

from PySide6 import QtWidgets
from PySide6.QtCore import QDateTime, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices

from subject_db import app as subject_db_app
from subject_db.db import FILE_ROLES, SESSION_KINDS

STATUS_COLORS = {'done': '#5fd38d', 'failed': '#ff6b6b', 'running': '#ffd166',
                 'cancelled': '#9aa3ad', 'interrupted': '#f4a261'}


def _when(iso):
    if not iso:
        return ''
    return iso.replace('T', ' ')


def _duration(start, end):
    if not start or not end:
        return ''
    a = QDateTime.fromString(start, Qt.ISODate)
    b = QDateTime.fromString(end, Qt.ISODate)
    secs = a.secsTo(b)
    if secs < 0:
        return ''
    if secs < 60:
        return f'{secs} s'
    if secs < 3600:
        return f'{secs // 60} min {secs % 60:02d} s'
    return f'{secs // 3600} h {(secs % 3600) // 60:02d} min'


def _table(headers):
    t = QtWidgets.QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    t.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    t.setWordWrap(False)
    return t


def _item(text, data=None, color=None, tip=None):
    it = QtWidgets.QTableWidgetItem(str(text))
    if data is not None:
        it.setData(Qt.UserRole, data)
    if color:
        it.setForeground(QColor(color))
    if tip:
        it.setToolTip(tip)
    return it


class SubjectsDialog(QtWidgets.QDialog):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.db = subject_db_app.get_db()
        self.setWindowTitle("Subjects & Sessions")
        self.resize(1250, 720)
        root = QtWidgets.QVBoxLayout(self)

        # toolbar
        bar = QtWidgets.QHBoxLayout()
        self.button_add = QtWidgets.QPushButton("Add Subject…")
        self.button_scan = QtWidgets.QPushButton("Scan Data Folder…")
        self.button_scan.setToolTip("Find sub-<id>/ses-<x> subjects and their MRI, registration, "
                                    "trajectory plans and recordings under a folder")
        self.button_roots = QtWidgets.QPushButton("Data Roots…")
        self.button_roots.setToolTip("Folders file paths are stored relative to: if a drive or "
                                     "folder moved, relink it here once for every file under it")
        for b in (self.button_add, self.button_scan, self.button_roots):
            b.setMinimumHeight(32)
            bar.addWidget(b)
        bar.addStretch(1)
        self.label_db = QtWidgets.QLabel()
        self.label_db.setStyleSheet('color: #9aa3ad;')
        bar.addWidget(self.label_db)
        root.addLayout(bar)

        split = QtWidgets.QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # subjects
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search subjects…")
        self.search.setClearButtonEnabled(True)
        self.filter = QtWidgets.QComboBox()
        lv.addWidget(self.search)
        lv.addWidget(self.filter)
        self.subjects = _table(["Subject", "Species", "Experiments", "Last active"])
        lv.addWidget(self.subjects, 1)
        split.addWidget(left)

        # tabs
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._details_tab(), "Details")
        self.sessions = _table(["Kind", "Session", "Last opened", "Operations", "Saved plan"])
        self.tabs.addTab(self._with_buttons(self.sessions, [
            ("Resume", self._resume, "Reopen this session where the app can pick it up"),
            ("Remove from List", self._remove_session, "Forget this entry (no files are touched)"),
        ]), "Sessions")
        self.operations = _table(["Operation", "Status", "Started", "Duration", "Message"])
        self.operations.itemDoubleClicked.connect(lambda _: self._show_operation())
        self.tabs.addTab(self._with_buttons(self.operations, [
            ("Details…", self._show_operation, "Parameters and full message"),
        ]), "Operations")
        self.files = _table(["Role", "Session", "Path", ""])
        self.files.itemDoubleClicked.connect(lambda _: self._reveal_file())
        self.tabs.addTab(self._with_buttons(self.files, [
            ("Add File…", self._add_file, "Point to a file of this subject that isn't in the "
                                          "usual sub-<id>/ses-<x> folders"),
            ("Add Folder…", lambda: self._add_file(folder=True), "Point to a folder of this subject "
                                                                  "(e.g. its raw scanner data)"),
            ("Locate…", self._locate_file, "A file moved: find it again"),
            ("Show in Folder", self._reveal_file, None),
            ("Remove", self._remove_file, "Forget this entry (the file itself is not touched)"),
        ]), "Files")
        split.addWidget(self.tabs)
        split.setSizes([480, 770])

        close = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        root.addWidget(close)

        self.button_add.clicked.connect(self._add_subject)
        self.button_scan.clicked.connect(self._scan)
        self.button_roots.clicked.connect(self._edit_roots)
        self.search.textChanged.connect(lambda _: self.refresh_subjects())
        self.filter.currentIndexChanged.connect(lambda _: self.refresh_subjects())
        self.subjects.itemSelectionChanged.connect(self._subject_changed)

        if self.db is None:
            QtWidgets.QMessageBox.critical(self, "Subject database",
                                           "The subject database could not be opened; "
                                           "see the log for the reason.")
            return
        self.label_db.setText(f"Database: {self.db.path}")
        self._refresh_filter()
        self.refresh_subjects(select=subject_db_app.current_subject(mw))

    # ------------------------------------------------------------ layout --
    def _with_buttons(self, table, buttons):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        v.addWidget(table, 1)
        row = QtWidgets.QHBoxLayout()
        for text, slot, tip in buttons:
            b = QtWidgets.QPushButton(text)
            b.setMinimumHeight(30)
            if tip:
                b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        return w

    def _details_tab(self):
        w = QtWidgets.QWidget()
        form = QtWidgets.QFormLayout(w)
        self.label_code = QtWidgets.QLabel()
        self.label_code.setStyleSheet('font-size: 16pt; font-weight: bold;')
        self.edit_species = QtWidgets.QComboBox(); self.edit_species.setEditable(True)
        self.edit_species.addItems(['', 'rat', 'mouse', 'macaque', 'marmoset', 'ferret'])
        self.edit_strain = QtWidgets.QLineEdit()
        self.edit_sex = QtWidgets.QComboBox(); self.edit_sex.addItems(['', 'female', 'male', 'unknown'])
        self.edit_notes = QtWidgets.QPlainTextEdit()
        self.edit_notes.setMaximumHeight(110)
        self.experiments = QtWidgets.QListWidget()
        self.experiments.setMaximumHeight(170)
        exp_row = QtWidgets.QHBoxLayout()
        self.button_new_type = QtWidgets.QPushButton("New Experiment Type…")
        self.button_new_type.clicked.connect(self._new_experiment_type)
        exp_row.addWidget(self.button_new_type)
        exp_row.addStretch(1)
        self.label_counts = QtWidgets.QLabel()
        self.label_counts.setStyleSheet('color: #9aa3ad;')
        self.button_save = QtWidgets.QPushButton("Save Details")
        self.button_save.setMinimumHeight(32)
        self.button_save.clicked.connect(self._save_details)
        self.button_delete = QtWidgets.QPushButton("Delete Subject…")
        self.button_delete.clicked.connect(self._delete_subject)
        form.addRow(self.label_code)
        form.addRow("Species", self.edit_species)
        form.addRow("Strain", self.edit_strain)
        form.addRow("Sex", self.edit_sex)
        form.addRow("Experiments", self.experiments)
        form.addRow("", exp_row)
        form.addRow("Notes", self.edit_notes)
        form.addRow(self.label_counts)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.button_save)
        buttons.addStretch(1)
        buttons.addWidget(self.button_delete)
        form.addRow(buttons)
        return w

    # ---------------------------------------------------------- subjects --
    def _refresh_filter(self):
        current = self.filter.currentText()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem("All experiment types")
        for e in self.db.list_experiment_types():
            self.filter.addItem(e['name'])
        i = self.filter.findText(current)
        self.filter.setCurrentIndex(max(i, 0))
        self.filter.blockSignals(False)

    def refresh_subjects(self, select=None):
        if select is None:
            select = self.subject_id()
        experiment = self.filter.currentText() if self.filter.currentIndex() > 0 else None
        rows = self.db.list_subjects(self.search.text().strip(), experiment)
        self.subjects.blockSignals(True)
        self.subjects.setRowCount(0)
        target = None
        for r in rows:
            i = self.subjects.rowCount()
            self.subjects.insertRow(i)
            self.subjects.setItem(i, 0, _item(r['code'], r['id']))
            self.subjects.setItem(i, 1, _item(r['species']))
            self.subjects.setItem(i, 2, _item(r['experiments'] or ''))
            self.subjects.setItem(i, 3, _item((r['last_activity'] or '')[:10],
                                              tip=_when(r['last_activity'])))
            if select is not None and (r['id'] == select or str(select).lower()
                                       in (r['code'].lower(), f"sub-{r['code'].lower()}")):
                target = i
        self.subjects.resizeColumnsToContents()
        self.subjects.blockSignals(False)
        if rows:
            self.subjects.selectRow(target if target is not None else 0)
        self._subject_changed()

    def subject_id(self):
        row = self.subjects.currentRow()
        it = self.subjects.item(row, 0) if row >= 0 else None
        return it.data(Qt.UserRole) if it is not None else None

    def _subject_changed(self):
        sid = self.subject_id()
        self.tabs.setEnabled(sid is not None)
        if sid is None:
            self.label_code.setText("No subject selected")
            for t in (self.sessions, self.operations, self.files):
                t.setRowCount(0)
            return
        s = self.db.get_subject(sid)
        self.label_code.setText(f"sub-{s['code']}")
        self.edit_species.setCurrentText(s['species'])
        self.edit_strain.setText(s['strain'])
        self.edit_sex.setCurrentText(s['sex'])
        self.edit_notes.setPlainText(s['notes'])
        mine = set(self.db.subject_experiments(sid))
        self.experiments.clear()
        for e in self.db.list_experiment_types():
            it = QtWidgets.QListWidgetItem(e['name'])
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if e['name'] in mine else Qt.Unchecked)
            if e['description']:
                it.setToolTip(e['description'])
            self.experiments.addItem(it)
        self._fill_sessions(sid)
        self._fill_operations(sid)
        self._fill_files(sid)
        self.label_counts.setText(f"{self.sessions.rowCount()} sessions · "
                                  f"{self.operations.rowCount()} operations · "
                                  f"{self.files.rowCount()} files")

    def _add_subject(self):
        code, ok = QtWidgets.QInputDialog.getText(
            self, "Add Subject", "Subject ID (as in its sub-<ID> folders):",
            text=subject_db_app.current_subject(self.mw) or '')
        if ok and code.strip():
            sid = self.db.ensure_subject(code)
            self.refresh_subjects(select=sid)

    def _save_details(self):
        sid = self.subject_id()
        if sid is None:
            return
        self.db.update_subject(sid, species=self.edit_species.currentText().strip(),
                               strain=self.edit_strain.text().strip(),
                               sex=self.edit_sex.currentText(),
                               notes=self.edit_notes.toPlainText())
        names = [self.experiments.item(i).text() for i in range(self.experiments.count())
                 if self.experiments.item(i).checkState() == Qt.Checked]
        self.db.set_subject_experiments(sid, names)
        self.refresh_subjects(select=sid)

    def _new_experiment_type(self):
        name, ok = QtWidgets.QInputDialog.getText(
            self, "New Experiment Type",
            "Name (e.g. Acute recording, Chronic implant, Optogenetics):")
        if not (ok and name.strip()):
            return
        desc, _ = QtWidgets.QInputDialog.getText(self, "New Experiment Type",
                                                 "Description (optional):")
        self.db.ensure_experiment_type(name.strip(), desc.strip())
        checked = [self.experiments.item(i).text() for i in range(self.experiments.count())
                   if self.experiments.item(i).checkState() == Qt.Checked]
        self._refresh_filter()
        self._subject_changed()
        for i in range(self.experiments.count()):          # keep unsaved ticks, tick the new one
            it = self.experiments.item(i)
            if it.text() in checked or it.text().lower() == name.strip().lower():
                it.setCheckState(Qt.Checked)

    def _delete_subject(self):
        sid = self.subject_id()
        if sid is None:
            return
        code = self.db.get_subject(sid)['code']
        ok = QtWidgets.QMessageBox.question(
            self, "Delete Subject",
            f"Remove sub-{code} and its file list from the database?\n\n"
            "Only the database entries go: no data files are deleted. Its sessions and "
            "operations stay in the history without a subject.")
        if ok == QtWidgets.QMessageBox.Yes:
            self.db.delete_subject(sid)
            self.refresh_subjects()

    # ---------------------------------------------------------- sessions --
    def _fill_sessions(self, sid):
        t = self.sessions
        t.setRowCount(0)
        for r in self.db.list_sessions(sid):
            i = t.rowCount()
            t.insertRow(i)
            entry = json.loads(r['entry_json'])
            t.setItem(i, 0, _item(SESSION_KINDS.get(r['kind'], r['kind']), r['id']))
            t.setItem(i, 1, _item(r['label'], tip=entry.get('path') or ''))
            t.setItem(i, 2, _item(_when(r['last_opened_at'])))
            t.setItem(i, 3, _item(r['n_operations'] or ''))
            if r['plan_shanks'] is not None:
                t.setItem(i, 4, _item(f"{r['plan_shanks']} shank(s)",
                                      tip="Resume offers to continue this plan"))
        t.resizeColumnsToContents()
        if t.rowCount():
            t.selectRow(0)

    def _selected(self, table):
        row = table.currentRow()
        it = table.item(row, 0) if row >= 0 else None
        return it.data(Qt.UserRole) if it is not None else None

    def _resume(self):
        session_id = self._selected(self.sessions)
        if session_id is None:
            return
        r = self.db.conn.execute('SELECT kind, entry_json FROM work_sessions WHERE id=?',
                                 (session_id,)).fetchone()
        entry = json.loads(r['entry_json'])
        path = entry.get('path')
        if path and not os.path.exists(path):
            QtWidgets.QMessageBox.warning(
                self, "File not found",
                f"This session's file is not where it was:\n{path}\n\n"
                "If its drive or folder moved, relink it under Data Roots, or locate the "
                "file in the Files tab, then open it from there.")
            return
        self.accept()
        self.mw._restore_session_entry(r['kind'], entry)

    def _remove_session(self):
        session_id = self._selected(self.sessions)
        if session_id is not None:
            self.db.delete_session(session_id)
            self._subject_changed()

    # -------------------------------------------------------- operations --
    def _fill_operations(self, sid):
        t = self.operations
        t.setRowCount(0)
        for r in self.db.list_operations(sid):
            i = t.rowCount()
            t.insertRow(i)
            msg = (r['message'] or '').strip().splitlines()
            t.setItem(i, 0, _item(r['name'].replace('_', ' '), r['id']))
            t.setItem(i, 1, _item(r['status'], color=STATUS_COLORS.get(r['status'])))
            t.setItem(i, 2, _item(_when(r['started_at'])))
            t.setItem(i, 3, _item(_duration(r['started_at'], r['finished_at'])))
            t.setItem(i, 4, _item(msg[-1] if msg else '', tip=r['message'] or None))
        t.resizeColumnsToContents()

    def _show_operation(self):
        op_id = self._selected(self.operations)
        if op_id is None:
            return
        r = self.db.conn.execute('SELECT * FROM operations WHERE id=?', (op_id,)).fetchone()
        params = json.dumps(json.loads(r['params_json']), indent=2)
        outputs = [self.db.resolve(f) for f in self.db.conn.execute(
            'SELECT * FROM files WHERE operation_id=?', (op_id,))]
        text = (f"{r['name']} — {r['status']}\nstarted {_when(r['started_at'])}"
                f"{', finished ' + _when(r['finished_at']) if r['finished_at'] else ''}\n")
        if outputs:
            text += "\nOutputs:\n" + "\n".join(outputs) + "\n"
        if r['message']:
            text += f"\nMessage:\n{r['message']}\n"
        text += f"\nParameters:\n{params}"
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(f"Operation: {r['name']}")
        dlg.resize(760, 560)
        v = QtWidgets.QVBoxLayout(dlg)
        view = QtWidgets.QPlainTextEdit(text)
        view.setReadOnly(True)
        v.addWidget(view)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        v.addWidget(bb)
        dlg.exec()

    # ------------------------------------------------------------- files --
    def _fill_files(self, sid):
        t = self.files
        t.setRowCount(0)
        for r in self.db.list_files(sid):
            i = t.rowCount()
            t.insertRow(i)
            path = self.db.resolve(r)
            exists = os.path.exists(path)
            t.setItem(i, 0, _item(FILE_ROLES.get(r['role'], r['role']), r['id']))
            t.setItem(i, 1, _item(r['session_label']))
            shown = path
            if r['root_id'] is not None:
                root = self.db.conn.execute('SELECT name FROM data_roots WHERE id=?',
                                            (r['root_id'],)).fetchone()
                shown = f"{root['name']}/{r['path']}"
            t.setItem(i, 2, _item(shown, color=None if exists else STATUS_COLORS['failed'],
                                  tip=path if exists else f"Missing: {path}"))
            t.setItem(i, 3, _item('' if exists else 'missing', color=STATUS_COLORS['failed']))
        t.resizeColumnsToContents()

    def _add_file(self, folder=False):
        sid = self.subject_id()
        if sid is None:
            return
        if folder:
            path = QtWidgets.QFileDialog.getExistingDirectory(self, "Folder of this subject")
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "File of this subject")
        if not path:
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("What is this?")
        form = QtWidgets.QFormLayout(dlg)
        form.addRow(QtWidgets.QLabel(path))
        role = QtWidgets.QComboBox()
        for key, label in FILE_ROLES.items():
            role.addItem(label, key)
        role.setCurrentIndex(role.findData('raw_bruker' if folder else 'other'))
        session = QtWidgets.QLineEdit()
        from subject_db.db import session_from_path
        session.setText(session_from_path(path))
        session.setPlaceholderText("e.g. ses-pre (optional)")
        notes = QtWidgets.QLineEdit()
        form.addRow("Role", role)
        form.addRow("Session", session)
        form.addRow("Notes", notes)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() != QtWidgets.QDialog.Accepted:
            return
        self.db.add_file(path, role.currentData(), sid, session_label=session.text().strip(),
                         source='user', notes=notes.text().strip())
        self._subject_changed()
        self.tabs.setCurrentIndex(3)

    def _locate_file(self):
        fid = self._selected(self.files)
        if fid is None:
            return
        row = self.db.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        name = os.path.basename(row['path'])
        choice = QtWidgets.QMessageBox(self)
        choice.setWindowTitle("Locate File")
        choice.setText(f"Find {name}:")
        pick = choice.addButton("Pick the File…", QtWidgets.QMessageBox.AcceptRole)
        search = choice.addButton("Search a Folder…", QtWidgets.QMessageBox.ActionRole)
        choice.addButton(QtWidgets.QMessageBox.Cancel)
        choice.exec()
        if choice.clickedButton() is pick:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, f"Where is {name}?")
            if path:
                self.db.move_file(fid, path)
        elif choice.clickedButton() is search:
            top = QtWidgets.QFileDialog.getExistingDirectory(self, f"Search for {name} under…")
            if top:
                found = self.db.locate_moved(fid, [top])
                if found is None:
                    QtWidgets.QMessageBox.information(self, "Locate File",
                                                      f"{name} was not found under\n{top}")
        self._subject_changed()

    def _reveal_file(self):
        fid = self._selected(self.files)
        if fid is None:
            return
        row = self.db.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        path = self.db.resolve(row)
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        if os.path.isdir(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def _remove_file(self):
        fid = self._selected(self.files)
        if fid is not None:
            self.db.remove_file(fid)
            self._subject_changed()

    # ----------------------------------------------------- scan & roots --
    def _scan(self):
        start = (self.db.list_roots()[0]['path'] if self.db.list_roots() else '')
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Data folder with sub-<id> subject folders (or one sub-<id> folder)", start)
        if not folder:
            return
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = self.db.scan_root(folder)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        QtWidgets.QMessageBox.information(
            self, "Scan Data Folder",
            f"Found {result['subjects']} subject(s) and indexed {result['files']} file(s) under\n"
            f"{folder}" + ("" if result['subjects'] else
                           "\n\nNo sub-<id> folders here: point to the folder that contains "
                           "them, or add files by hand in a subject's Files tab."))
        self.refresh_subjects()

    def _edit_roots(self):
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("Data Roots")
        dlg.resize(760, 320)
        v = QtWidgets.QVBoxLayout(dlg)
        v.addWidget(QtWidgets.QLabel(
            "File paths under these folders are stored relative to them. If one moved "
            "(another drive letter, a remounted share), relink it once here."))
        t = _table(["Name", "Folder", ""])
        v.addWidget(t, 1)

        def fill():
            t.setRowCount(0)
            for r in self.db.list_roots():
                i = t.rowCount()
                t.insertRow(i)
                ok = os.path.isdir(r['path'])
                t.setItem(i, 0, _item(r['name'], r['id']))
                t.setItem(i, 1, _item(r['path'], color=None if ok else STATUS_COLORS['failed']))
                t.setItem(i, 2, _item('' if ok else 'not found', color=STATUS_COLORS['failed']))
            t.resizeColumnsToContents()

        def relink():
            rid = self._selected(t)
            if rid is None:
                return
            folder = QtWidgets.QFileDialog.getExistingDirectory(dlg, "New location of this folder")
            if folder:
                self.db.relink_root(rid, folder)
                fill()

        def add():
            folder = QtWidgets.QFileDialog.getExistingDirectory(dlg, "Add a data root")
            if folder:
                name, ok = QtWidgets.QInputDialog.getText(dlg, "Data Root", "Name:",
                                                          text=os.path.basename(folder))
                if ok:
                    self.db.add_root(name.strip() or os.path.basename(folder), folder)
                    fill()

        row = QtWidgets.QHBoxLayout()
        for text, slot in (("Relink…", relink), ("Add Root…", add)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch(1)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        row.addWidget(bb)
        v.addLayout(row)
        fill()
        dlg.exec()
        self._subject_changed()


def show(mw):
    dlg = SubjectsDialog(mw)
    dlg.exec()
