# This Python file uses the following encoding: utf-8
"""
Home page: the subject and folders every process shares, plus fetching the
animal's MRI data from the scanner server (gui_utils/tab_home.ui).

What's entered here lives in MainWindow.session (a plain dict), not in the
widgets, because core/load_MRI_file.py's restart_gui() rebuilds all of
mw.ui -- this page included -- whenever a new main image loads. HomePage is
re-created for each build and fills the new widgets back in from it.

How the other processes use it:
- the Animal ID and Data folder decide where every file picker opens
  (paths_config.get_raw_base -> <Data folder>/sub-<Animal ID> when it exists);
- the folders are applied to paths_config._paths in memory, so Atlas
  Registration's own fields and the atlas loader pick them up ("Save Folders
  as Defaults" also writes them to paths_config.json);
- the fetch controls keep their original widget names, so samri_main.py's
  SAMRI_InputDialog drives them exactly as it did on the old SAMRI tab.
"""
import glob
import html
import os

from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy

import paths_config
from gui_utils import theme
from paths_config import _paths, save_paths
from mrid_utils.atlas_registry import ATLASES


def initial_session():
    """MainWindow.session's starting values (from paths_config)."""
    return {
        'animal_id': '',
        'raw_base': _paths.get('raw_base', ''),
        'raw_base_samri': _paths.get('raw_base_samri', ''),
        'atlas_folder': _paths.get('atlas_folder', ''),
    }


def animal_folder(data_root, animal_id):
    """<Data folder>/sub-<Animal ID> (accepts IDs typed with or without 'sub-')."""
    animal_id = animal_id.strip()
    if not animal_id or not data_root:
        return None
    if not animal_id.startswith('sub-'):
        animal_id = f'sub-{animal_id}'
    return os.path.join(data_root, animal_id)


def scan_animal(data_root, raw_base_samri, animal_id):
    """What already exists for this animal, for the overview panel.

    Returns {'folder', 'exists', 'fetched', 'sessions': [{'name', 'mri',
    'registered', 'ephys'}]}. Layout per the README's "Data folder
    structure" and samri_main.py: DATA/sub-<id>/ses-*/anat|registration|...,
    raw fetched data in <MRI raw-data folder>/<id>.
    """
    folder = animal_folder(data_root, animal_id)
    bare_id = animal_id.strip()
    bare_id = bare_id[4:] if bare_id.startswith('sub-') else bare_id
    info = {'folder': folder, 'exists': bool(folder) and os.path.isdir(folder),
            'fetched': bool(bare_id and raw_base_samri)
                       and os.path.isdir(os.path.join(raw_base_samri, bare_id)),
            'sessions': []}
    if not info['exists']:
        return info
    session_dirs = sorted(d for d in glob.glob(os.path.join(folder, 'ses-*')) if os.path.isdir(d))
    if not session_dirs:            # flat layout: anat/, ephys/ directly under the animal
        session_dirs = [folder]
    for d in session_dirs:
        nii = [p for p in glob.glob(os.path.join(d, 'anat', '*.nii*')) if '-mask' not in p]
        dats = glob.glob(os.path.join(d, '**', '*.dat'), recursive=True)
        info['sessions'].append({
            'name': os.path.basename(d) if d != folder else '(no ses- folders)',
            'mri': len(nii),
            'registered': os.path.exists(os.path.join(d, 'registration', 'output_Composite.h5')),
            'ephys': len(dats),
        })
    return info


def overview_html(info, animal_id):
    if not animal_id.strip():
        return "Enter an Animal ID to see its data."
    ok = f"<span style='color:{theme.GREEN};'>✓</span>"
    no = f"<span style='color:{theme.TEXT_DIM};'>–</span>"
    fetched = (f"{ok} raw MRI data fetched" if info['fetched']
               else f"{no} raw MRI data not fetched yet (use Fetch MRI Data from Server)")
    if not info['exists']:
        where = html.escape(info['folder'] or "(set the Data folder)")
        return (f"{fetched}<br>{no} no data folder yet: <code>{where}</code><br>"
                f"<span style='color:{theme.TEXT_DIM};'>It is created when Atlas Registration finishes "
                "(bias correction or registration).</span>")
    rows = "".join(
        f"<tr><td>{html.escape(s['name'])}</td>"
        f"<td align='center'>{s['mri'] or no}</td>"
        f"<td align='center'>{ok if s['registered'] else no}</td>"
        f"<td align='center'>{s['ephys'] or no}</td></tr>"
        for s in info['sessions'])
    return (f"{fetched}<br>Data folder: <code>{html.escape(info['folder'])}</code>"
            "<table cellpadding='8' style='margin-top:10px;'>"
            "<tr><th align='left'>Session</th><th>MRI scans</th>"
            "<th>Registered to atlas</th><th>Ephys recordings</th></tr>"
            f"{rows}</table>")


# The rest of the app uses a 12pt base font; the Home page is mostly
# whitespace otherwise, so it gets larger text and taller controls.
_HOME_STYLE = f"""
QWidget#tab_home QLabel, QWidget#tab_home QLineEdit, QWidget#tab_home QCheckBox,
QWidget#tab_home QPushButton {{ font-size: 16pt; }}
QWidget#tab_home QLineEdit {{ padding: 0 8px; }}
QWidget#tab_home QPushButton {{ padding: 0 16px; }}
QWidget#tab_home QPushButton#pushButton_fetch {{ font-size: 18pt; font-weight: bold;
    background-color: {theme.CYAN}; color: {theme.BG}; border-color: {theme.CYAN}; }}
QWidget#tab_home QPushButton#pushButton_fetch:hover {{ background-color: #6be3ff; }}
QWidget#tab_home QPushButton#pushButton_fetch:disabled {{ background-color: {theme.BG_PANEL}; color: {theme.TEXT_DISABLED}; border-color: {theme.BORDER_SOFT}; }}
QWidget#tab_home QGroupBox {{ font-size: 17pt; font-weight: bold; padding-top: 18px; margin-top: 14px; }}
QWidget#tab_home QLabel#label_homeTitle {{ font-size: 28pt; font-weight: bold; }}
QWidget#tab_home QLabel#label_homeIntro {{ font-size: 17pt; color: {theme.TEXT_DIM}; }}
QWidget#tab_home QLabel#label_overview {{ font-size: 16pt; }}
"""


class HomePage:
    def __init__(self, mw):
        self.mw = mw
        ui = mw.ui
        session = mw.session
        ui.tab_home.setStyleSheet(_HOME_STYLE)
        ui.label_homeTitle.setStyleSheet(f'font-size: 28pt; font-weight: bold; color: {theme.TEXT};')
        for grid in (ui.gridLayout_subject, ui.gridLayout_fetch):
            grid.setVerticalSpacing(12)
            grid.setHorizontalSpacing(14)
            grid.setContentsMargins(18, 10, 18, 14)
        ui.verticalLayout_overview.setContentsMargins(18, 10, 18, 12)
        ui.verticalLayout_home.setContentsMargins(28, 8, 28, 12)
        ui.verticalLayout_home.setSpacing(10)
        # Heights set on the widgets, not in the stylesheet: a QSS
        # min-height doesn't reach the grid's row heights, so rows overlap.
        for w in ui.tab_home.findChildren(QLineEdit) + ui.tab_home.findChildren(QPushButton):
            w.setMinimumHeight(40)
        ui.pushButton_fetch.setMinimumHeight(54)
        for w in (ui.pushButton_continue, ui.pushButton_re_fetch, ui.pushButton_saveDefaults):
            w.setMinimumHeight(46)
        # The two top boxes keep their full height; the overview gives way.
        for box in (ui.groupBox_subject, ui.groupBox_fetch):
            box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        # The overview table can grow long (one row per session): it scrolls
        # inside its box instead of squeezing the controls above it.
        scroll = QScrollArea(ui.groupBox_overview)
        scroll.setObjectName('scrollArea_overview')
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        ui.verticalLayout_overview.removeWidget(ui.label_overview)
        scroll.setWidget(ui.label_overview)
        ui.verticalLayout_overview.addWidget(scroll)
        # the subject database: every subject, its experiments, data,
        # sessions to resume and what was run on it (subject_db/)
        subjects_row = QHBoxLayout()
        subjects_row.addStretch(1)
        self.button_subjects = QPushButton("Subjects && Sessions…")
        self.button_subjects.setObjectName('pushButton_subjects')
        self.button_subjects.setMinimumHeight(40)
        self.button_subjects.setToolTip("All subjects: experiment types, where their data is, "
                                        "sessions to resume, and what IMPLAnT ran on them")
        self.button_subjects.clicked.connect(mw.show_subjects)
        subjects_row.addWidget(self.button_subjects)
        ui.verticalLayout_overview.insertLayout(0, subjects_row)
        ui.groupBox_overview.setMinimumHeight(150)
        # "Control IMPLAnT from Claude": on/off + setup instructions
        # (claude_link/home_box.py), between the top row and the overview
        from claude_link import home_box
        claude_box = home_box.build(mw)
        claude_box.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        ui.verticalLayout_home.insertWidget(
            ui.verticalLayout_home.indexOf(ui.groupBox_overview), claude_box)
        ui.verticalLayout_home.setStretchFactor(ui.groupBox_overview, 1)

        # Fetch controls: original widget names, original logic.
        from samri.samri_main import SAMRI_InputDialog
        self.fetch = SAMRI_InputDialog(mw)

        ui.lineEdit_animalid.setText(session['animal_id'])
        ui.lineEdit_dataFolder.setText(session['raw_base'])
        ui.lineEdit_rawBase.setText(session['raw_base_samri'])
        ui.lineEdit_atlasFolder.setText(session['atlas_folder'])
        self.fetch.check_rawbase()

        ui.lineEdit_animalid.textChanged.connect(self._on_animal_changed)
        ui.lineEdit_dataFolder.textChanged.connect(
            lambda t: self._set_folder('raw_base', t))
        ui.lineEdit_rawBase.textChanged.connect(
            lambda t: self._set_folder('raw_base_samri', t))
        ui.lineEdit_atlasFolder.textChanged.connect(
            lambda t: self._set_folder('atlas_folder', t))
        ui.pushButton_browseData.clicked.connect(
            lambda: self._browse(ui.lineEdit_dataFolder, "Select the DATA folder"))
        ui.pushButton_browseAtlasFolder.clicked.connect(
            lambda: self._browse(ui.lineEdit_atlasFolder, "Select the atlas folder"))
        ui.pushButton_changeAtlas.clicked.connect(self._change_atlas)
        ui.pushButton_saveDefaults.clicked.connect(self._save_defaults)

        self._on_animal_changed(session['animal_id'])
        self.refresh_atlas_label()

    # -- session --------------------------------------------------------------

    def _on_animal_changed(self, text):
        self.mw.session['animal_id'] = text.strip()
        paths_config.set_session_animal(text.strip())
        self.refresh_overview()

    def _set_folder(self, key, text):
        self.mw.session[key] = text
        # Folders that exist are used right away (in memory); "Save Folders
        # as Defaults" is what makes them stick for the next start.
        if os.path.isdir(text):
            _paths[key] = text
        self.refresh_overview()

    def _browse(self, line_edit, title):
        start = line_edit.text() if os.path.isdir(line_edit.text()) else os.path.expanduser('~')
        path = QFileDialog.getExistingDirectory(self.mw, title, start)
        if path:
            line_edit.setText(path)

    def _change_atlas(self):
        from mrid_utils import atlas_switch
        atlas_switch.show_atlas_selector(self.mw)
        self.refresh_atlas_label()

    def _save_defaults(self):
        session = self.mw.session
        missing = [name for key, name in (('raw_base', 'Data folder'),
                                          ('raw_base_samri', 'MRI raw-data folder'),
                                          ('atlas_folder', 'Atlas folder'))
                   if not os.path.isdir(session[key])]
        if missing:
            QMessageBox.warning(self.mw, "Folder not found",
                                "These folders don't exist, so nothing was saved:\n"
                                + "\n".join(missing))
            return
        save_paths(raw_base=session['raw_base'], raw_base_samri=session['raw_base_samri'],
                   atlas_folder=session['atlas_folder'])
        QMessageBox.information(self.mw, "Saved",
                                "These folders will be used the next time IMPLAnT starts.")

    # -- display --------------------------------------------------------------

    def refresh_atlas_label(self):
        entry = ATLASES.get(_paths.get('active_atlas'))
        self.mw.ui.label_atlasName.setText(entry['display_name'] if entry else '-')

    def refresh_overview(self):
        s = self.mw.session
        info = scan_animal(s['raw_base'], s['raw_base_samri'], s['animal_id'])
        self.mw.ui.label_overview.setText(overview_html(info, s['animal_id']))
