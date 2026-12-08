# This Python file uses the following encoding: utf-8
"""Fetch + one-time conversion of the DSURQE mouse atlas (mrid_utils/
atlas_registry.py's "mouse_dsurqe" entry) into the same file layout every
other atlas uses under atlas_folder/<subfolder>/.

Single source: the `mouse-brain-templates` package (IBT-FMI/mouse-brain-
templates_generator), distributed as a tarball on resources.chymera.eu --
the exact tarball vendored SAMRI's own README (samri/README.md) already
documents installing system-wide for its native template="mouse" support.
Verified 2026-09-21 by downloading and inspecting it directly: this ONE
tarball already bundles the 40um template/labels/mask AND the 200um
registration template/mask together, produced by the same pipeline --
confirmed (by comparing NIfTI affines) that the 40um and 200um files share
an identical physical origin/orientation (RAS, origin (-6.27, -10.60,
-7.88) mm), just different voxel spacing (0.04mm vs 0.2mm, exactly 5x). That
means they're on the same physical grid, which is exactly what samri_main.
py's _do_registration/_build_fixed_moving_correspondence needs to produce
geometrically correct channel-to-region mapping when registering at 200um
but mapping onto the finer 40um grid (see mrid_utils/atlas_registry.py's
mouse_dsurqe entry docstring). No separate Mouse Imaging Centre download is
needed.

Not yet checksum-pinned (unlike atlas_fetch.py's WHS bundle) since this
isn't an IMPLAnT-published release -- verify the observed SHA-256 once
downloaded for real and hardcode it here as a fast-follow, same pattern as
ATLAS_BUNDLE_SHA256.
"""
import colorsys
import csv
import io
import os
import tarfile
import tempfile

import nibabel as nib
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

import requests

from paths_config import _paths
from mrid_utils.atlas_registry import ATLASES

DSURQE_BUNDLE_URL = "https://resources.chymera.eu/distfiles/mouse-brain-templates-0.5.3.tar.xz"
_TAR_PREFIX = "mouse-brain-templates-0.5.3/"

# Registry file key -> member name inside the tarball. Every one of these is
# a plain, uncompressed .nii inside the archive; written out gzip-compressed
# (via nibabel) to match every other atlas's .nii.gz convention.
_NIFTI_MEMBERS = {
    'atlas_template': 'dsurqec_40micron.nii',
    'atlas_volume': 'dsurqec_40micron_labels.nii',
    'atlas_mask': 'dsurqec_40micron_mask.nii',
    'registration_template': 'dsurqec_200micron.nii',
    'registration_mask': 'dsurqec_200micron_mask.nii',
}
_LABELS_CSV_MEMBER = 'dsurqe_labels.csv'

_DOWNLOAD_CHUNK_BYTES = 1024 * 1024  # 1MB


def _target_dir():
    return os.path.join(_paths['atlas_folder'], ATLASES['mouse_dsurqe']['subfolder'])


def _converted_files_present():
    entry = ATLASES['mouse_dsurqe']
    target_dir = _target_dir()
    return all(os.path.exists(os.path.join(target_dir, filename))
               for filename in entry['files'].values())


def _write_itk_snap_labels_from_dsurqe_csv(csv_text, path):
    """DSURQE's own dsurqe_labels.csv (columns: "Structure number",
    "Structure", "right label", "left label", "hierarchy", "tissue type")
    splits every bilateral structure into two separate label IDs and carries
    no RGB -- unlike WHS's single-ID-per-name-with-RGB itk_snap convention
    (mrid_utils.handlers.read_itk_snap_labels' expected format; confirmed
    against IMPLAnT's own WHS_SD_rat_atlas_v4.label, which has exactly ONE
    id for "Cornu ammonis 1", i.e. WHS isn't hemisphere-split at all).
    Emits TWO itk_snap rows per structure, one per hemisphere id, but
    deliberately reusing the SAME (unsuffixed) name for both -- matching
    WHS's existing single-name-per-region convention exactly, so name-based
    lookups (e.g. ephys/visualisation3D.py's atlas_ca1_region_name exact-
    match against a channel's region label) keep working the same way
    regardless of which hemisphere a given channel/voxel falls in, instead
    of silently only ever matching one hemisphere. RGB colors are
    procedurally generated (golden-angle hue rotation, not anatomically
    meaningful, just stable/distinct across runs) since DSURQE's own CSV has
    none; both hemisphere ids of one structure get the SAME color too."""
    reader = csv.DictReader(io.StringIO(csv_text))
    lines = [
        "################################################",
        "# ITK-SnAP Label Description File",
        "# IDX   -R-  -G-  -B-  -A--  VIS MSH  LABEL",
        "################################################",
        '    0     0    0    0        0  0  0    "Clear Label"',
    ]
    for row in reader:
        name = row['Structure'].strip().replace('"', "'")
        structure_number = int(row['Structure number'])
        hue = (structure_number * 0.6180339887498949) % 1.0
        r, g, b = (int(round(c * 255)) for c in colorsys.hsv_to_rgb(hue, 0.55, 0.95))
        for key in ('right label', 'left label'):
            idx = int(row[key])
            lines.append(f'{idx:>5} {r:>4} {g:>4} {b:>4}        1  1  0    "{name}"')
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def _convert(tar_path, progress_dialog):
    target_dir = _target_dir()
    os.makedirs(target_dir, exist_ok=True)
    entry = ATLASES['mouse_dsurqe']

    progress_dialog.setLabelText("Converting DSURQE mouse atlas…")
    QApplication.processEvents()

    with tarfile.open(tar_path, mode='r:xz') as tar:
        with tempfile.TemporaryDirectory() as extract_dir:
            for key, member_name in _NIFTI_MEMBERS.items():
                tar.extract(_TAR_PREFIX + member_name, path=extract_dir, filter='data')
                src_path = os.path.join(extract_dir, _TAR_PREFIX + member_name)
                img = nib.load(src_path)
                # gzip-compressed .nii.gz, matching every other atlas
                nib.save(img, os.path.join(target_dir, entry['files'][key]))

            labels_csv_bytes = tar.extractfile(_TAR_PREFIX + _LABELS_CSV_MEMBER).read()
            _write_itk_snap_labels_from_dsurqe_csv(
                labels_csv_bytes.decode('utf-8'),
                os.path.join(target_dir, entry['files']['atlas_labels']))


def ensure_dsurqe_atlas_available(parent_widget):
    """Returns True once every file ATLASES['mouse_dsurqe']['files'] names is
    present under atlas_folder/mouse_dsurqe/ -- either because they already
    were, or because this just downloaded (~600MB) + converted them. Returns
    False on failure (network, missing dependency, etc.) -- callers should
    leave whichever atlas was active before this call."""
    if _converted_files_present():
        return True

    tmp_path = None
    dlg = None
    try:
        response = requests.get(DSURQE_BUNDLE_URL, stream=True, timeout=30)
        response.raise_for_status()
        total_bytes = int(response.headers.get('Content-Length', 0))

        dlg = QProgressDialog("Downloading DSURQE mouse atlas bundle (~600MB)…",
                               "Cancel", 0, 100, parent_widget)
        dlg.setWindowTitle("Downloading Atlas Files")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)

        fd, tmp_path = tempfile.mkstemp(suffix='.tar.xz')
        received = 0
        with os.fdopen(fd, 'wb') as f:
            for chunk in response.iter_content(chunk_size=_DOWNLOAD_CHUNK_BYTES):
                if not chunk:
                    continue
                f.write(chunk)
                received += len(chunk)
                if total_bytes:
                    dlg.setValue(int(received / total_bytes * 100))
                QApplication.processEvents()
                if dlg.wasCanceled():
                    raise KeyboardInterrupt("Atlas download cancelled")
        dlg.setValue(100)

        _convert(tmp_path, dlg)

    except KeyboardInterrupt:
        return False
    except Exception as exc:
        QMessageBox.critical(
            parent_widget, "Atlas download failed",
            f"Could not download/convert the DSURQE mouse atlas:\n{exc}")
        return False
    finally:
        if dlg is not None:
            dlg.close()
        if tmp_path is not None and os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not _converted_files_present():
        QMessageBox.critical(
            parent_widget, "Atlas download failed",
            "The DSURQE bundle was downloaded and extracted, but the expected "
            f"files still aren't all present under {_target_dir()}.")
        return False

    return True
