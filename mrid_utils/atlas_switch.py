# This Python file uses the following encoding: utf-8
"""Single entry point for making a different registry atlas
(mrid_utils/atlas_registry.py) the active one -- ensures its files exist
(fetching/converting if needed), then repoints every _paths['atlas_*'] key
for the REST OF THIS SESSION ONLY (see switch_active_atlas: it updates the
in-memory _paths dict directly, deliberately never save_paths-ing the switch
to paths_config.json). WHS is always what a fresh launch starts on --
paths_config.py forces _paths['active_atlas'] back to DEFAULT_ATLAS right
after loading the file, regardless of what's on disk -- so persisting a
switch here would only ever be a silent no-op next launch, while still
needlessly rewriting the user's config file. Used both by AtlasSelectorDialog
below (the non-live surface, reachable via File -> Atlas... whenever the user
isn't already inside trajectory planning or the ephys 3D view) and by those
two screens' own live in-view switchers (trajectory_planning/registration.py's
TpRegistration.reload_atlas_view and ephys/visualisation3D.py's
Visualisation3D.reload_atlas_view). Persistent, per-subject pipelines (SAMRI
registration, the trajectory-planning label overlay, channel-to-region
mapping) never read _paths['active_atlas'] at all -- each instead gets an
explicit atlas/species choice of its own (a combobox at that specific entry
point: SAMRI tab, trajectory planning's FileInput dialog, electrode
localization's ChannelVariablesInput dialog -- see ensure_atlas_files_
available below, used by all three), so a switch made here can only ever
affect live visualization, never an analysis result."""
import os

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QLabel, QMessageBox, QVBoxLayout

from paths_config import _paths
from mrid_utils import atlas_fetch, atlas_fetch_brainglobe, atlas_fetch_dsurqe, atlas_fetch_nmt, atlas_fetch_mbm
from mrid_utils.atlas_registry import ATLASES, get_active_atlas_id


def _file_path(entry, key):
    """entry['files'][key], prefixed with entry['subfolder'] when the atlas
    keeps its converted files under a subfolder of atlas_folder rather than
    directly in it (see mrid_utils/atlas_registry.py)."""
    filename = entry['files'][key]
    return os.path.join(entry['subfolder'], filename) if entry['subfolder'] else filename


def _warn_if_unverified_stereotaxic(entry, parent_widget):
    """Stereotaxic reference points are unverified for some atlases (see
    that entry's own bregma_coords/lambda_coords comment in atlas_registry.
    py) -- warn loudly and let the user back out, rather than silently
    proceeding and having bregma/lambda-dependent features (misalignment
    guide line, stereotaxic coordinate readout) either crash or -- worse --
    silently use some other atlas' numbers. Returns True to proceed, False
    to abort. No-op (returns True) once both coordinates are actually set."""
    if entry['bregma_coords'] is not None and entry['lambda_coords'] is not None:
        return True
    proceed = QMessageBox.warning(
        parent_widget, "Unverified stereotaxic reference",
        f"{entry['display_name']} has no verified bregma/lambda voxel "
        "coordinates yet. Bregma/lambda picking, the misalignment "
        "reference line, and stereotaxic coordinate readouts will be "
        "unreliable until this is fixed.\n\nProceed anyway?",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    return proceed == QMessageBox.StandardButton.Yes


def ensure_atlas_files_available(atlas_id, parent_widget):
    """Returns True once atlas_id's files are actually present on disk
    (fetching/converting them first if needed), WITHOUT touching _paths at
    all -- the fetch-only half of switch_active_atlas, factored out for
    callers that pick an atlas explicitly for a specific analysis step
    (SAMRI tab, trajectory planning's FileInput dialog, electrode
    localization's ChannelVariablesInput dialog -- see each pin site's own
    comment) rather than changing the global live-visualization atlas.
    Returns False if the user declines the stereotaxic warning, cancels, or
    the fetch fails."""
    entry = ATLASES[atlas_id]
    if not _warn_if_unverified_stereotaxic(entry, parent_widget):
        return False
    if entry['source'] == 'bundle':
        return atlas_fetch.ensure_atlas_available(parent_widget)
    elif entry['source'] == 'brainglobe':
        return atlas_fetch_brainglobe.ensure_brainglobe_atlas_available(parent_widget, atlas_id)
    elif entry['source'] == 'dsurqe':
        return atlas_fetch_dsurqe.ensure_dsurqe_atlas_available(parent_widget)
    elif entry['source'] == 'nmt':
        return atlas_fetch_nmt.ensure_nmt_atlas_available(parent_widget)
    elif entry['source'] == 'mbm':
        return atlas_fetch_mbm.ensure_mbm_atlas_available(parent_widget)
    else:
        raise ValueError(f"Unknown atlas source: {entry['source']!r}")


def switch_active_atlas(atlas_id, parent_widget):
    """Returns True once atlas_id's files are available and _paths has been
    repointed to it, IN MEMORY ONLY -- deliberately not save_paths'd to
    paths_config.json, so the switch lasts only this session (see this
    module's own docstring for why). Returns False (leaving the previously
    active atlas untouched in _paths) if the user cancels or the fetch
    fails."""
    entry = ATLASES[atlas_id]

    if not ensure_atlas_files_available(atlas_id, parent_widget):
        return False

    _paths.update(
        active_atlas=atlas_id,
        atlas_volume=_file_path(entry, 'atlas_volume'),
        atlas_labels=_file_path(entry, 'atlas_labels'),
        atlas_template=_file_path(entry, 'atlas_template'),
        atlas_mask=_file_path(entry, 'atlas_mask'),
        atlas_dwi=_file_path(entry, 'atlas_dwi') if entry['has_dwi'] else None,
        atlas_bregma_coords=entry['bregma_coords'],
        atlas_lambda_coords=entry['lambda_coords'],
        atlas_ca1_region_name=entry['ca1_region_name'],
    )
    return True


class AtlasSelectorDialog(QDialog):
    """Reachable via File -> Atlas... (main_window.py) or wherever else
    ensure_atlas_available-style checks fire (electrode localization). Not
    needed inside trajectory planning or the ephys 3D view, which each get
    their own live in-view combo (see TpRegistration.reload_atlas_view and
    Visualisation3D.reload_atlas_view) -- this is for choosing the active
    atlas before entering one of the screens that don't. Either way the
    switch is session-only (see switch_active_atlas) and only ever affects
    visualization, never SAMRI registration or a saved analysis result."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose Atlas")
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Active atlas:"))

        self.combo = QComboBox()
        self._ids = list(ATLASES.keys())
        for atlas_id in self._ids:
            self.combo.addItem(ATLASES[atlas_id]['display_name'])
        current_id = get_active_atlas_id(_paths)
        if current_id in self._ids:
            self.combo.setCurrentIndex(self._ids.index(current_id))
        layout.addWidget(self.combo)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def chosen_atlas_id(self):
        return self._ids[self.combo.currentIndex()]


def show_atlas_selector(parent_widget):
    """Opens AtlasSelectorDialog; switches to whichever atlas the user
    picked (fetching/converting it first if needed). No-op if cancelled or
    the user re-picks the atlas that's already active."""
    dlg = AtlasSelectorDialog(parent_widget)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return
    atlas_id = dlg.chosen_atlas_id()
    if atlas_id == get_active_atlas_id(_paths):
        return
    switch_active_atlas(atlas_id, parent_widget)
