# This Python file uses the following encoding: utf-8
"""Fetch + one-time conversion of the NIMH Macaque Template v2.1 (symmetric)
with its ARM labels (mrid_utils/atlas_registry.py's "macaque_nmt" entry)
into the same file layout every other atlas uses under
atlas_folder/<subfolder>/.

Source: AFNI's official NMT_v2.1_sym.tgz (afni.nimh.nih.gov, 300 MB,
inspected 2026-12-12). It holds, all on one RAS grid in stereotaxic
(Horsley-Clarke) orientation with the NIfTI origin at ear-bar zero:

- NMT_v2.1_sym_SS.nii.gz        skull-stripped T1 template, 0.25 mm,
                                256 x 312 x 200 (the working volume)
- NMT_v2.1_sym_brainmask.nii.gz its brain mask
- ARM_6_in_NMT_v2.1_sym.nii.gz  the finest (level 6) labels of the ARM
                                atlas = CHARM (cortex) + SARM (subcortex),
                                684 labels split by hemisphere
- tables_ARM/ARM_key_6.txt      index -> name for those labels
- the same template/mask at 0.5 mm (NMT_v2.1_sym_05mm), used as the
  registration template -- same physical origin, half the resolution
  (like DSURQE's 200 um registration pair).

Cite Jung et al. 2021 (NMT v2 / CHARM) and Hartig et al. 2021 (SARM) when
using it; see atlas_registry.py.

Checksum-pinned to the archive inspected above.
"""
import colorsys
import hashlib
import os
import tarfile
import tempfile

import nibabel as nib
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

import requests

from paths_config import _paths
from mrid_utils.atlas_registry import ATLASES

ATLAS_ID = "macaque_nmt"
NMT_BUNDLE_URL = "https://afni.nimh.nih.gov/pub/dist/atlases/macaque/nmt/NMT_v2.1_sym.tgz"
NMT_BUNDLE_SHA256 = "35c8770f050403a8e77416521116131fddeead82c732f929fd70e1b0f0ddb51c"
_TAR_PREFIX = "NMT_v2.1_sym/"

# Registry file key -> member inside the archive (written out as .nii.gz)
_NIFTI_MEMBERS = {
    'atlas_template': 'NMT_v2.1_sym/NMT_v2.1_sym_SS.nii.gz',
    'atlas_mask': 'NMT_v2.1_sym/NMT_v2.1_sym_brainmask.nii.gz',
    'atlas_volume': 'NMT_v2.1_sym/supplemental_ARM/ARM_6_in_NMT_v2.1_sym.nii.gz',
    'registration_template': 'NMT_v2.1_sym_05mm/NMT_v2.1_sym_05mm_SS.nii.gz',
    'registration_mask': 'NMT_v2.1_sym_05mm/NMT_v2.1_sym_05mm_brainmask.nii.gz',
}
_LABELS_KEY_MEMBER = 'tables_ARM/ARM_key_6.txt'

_DOWNLOAD_CHUNK_BYTES = 1024 * 1024  # 1MB

# ARM's hemisphere prefixes: Cortex Left/Right, Subcortex Left/Right
_HEMISPHERE_PREFIXES = ('CL_', 'CR_', 'SL_', 'SR_')

# Hippocampal CA fields: ARM only has CA1-3 together, split anterior/
# posterior. All four ids (both hemispheres) share ONE name so the exact-
# match CA1 lookups (atlas_registry's ca1_region_name) cover all of them.
CA_FIELDS_NAME = "CA1-3 (hippocampus)"
_CA_FIELDS = ('CA1_3_anterior', 'CA1_3_posterior')


def _target_dir():
    return os.path.join(_paths['atlas_folder'], ATLASES[ATLAS_ID]['subfolder'])


def _converted_files_present():
    entry = ATLASES[ATLAS_ID]
    return all(os.path.exists(os.path.join(_target_dir(), filename))
               for filename in entry['files'].values())


def region_display_name(full_name):
    """'SL_dentate_gyrus_anterior' -> 'dentate gyrus anterior'. The same
    name for both hemispheres, like every other atlas here, so name-based
    lookups don't depend on the side."""
    name = full_name
    for prefix in _HEMISPHERE_PREFIXES:
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    if name in _CA_FIELDS:
        return CA_FIELDS_NAME
    return name.replace('_', ' ').replace('"', "'")


def write_itk_snap_labels_from_arm_key(key_text, path):
    """ARM_key_6.txt (tab-separated: Index, Abbreviation, Full_Name,
    First_Level, Last_Level; no colours) -> ITK-SNAP .label. Colours are
    generated (golden-angle hues), the same for both hemispheres of a
    region."""
    lines = [
        "################################################",
        "# ITK-SnAP Label Description File",
        "# NMT v2.1 ARM level 6 (CHARM + SARM)",
        "# IDX   -R-  -G-  -B-  -A--  VIS MSH  LABEL",
        "################################################",
        '    0     0    0    0        0  0  0    "Clear Label"',
    ]
    hues = {}
    for row in key_text.splitlines()[1:]:
        cols = row.split('\t')
        if len(cols) < 3 or not cols[0].strip().isdigit():
            continue
        idx = int(cols[0])
        name = region_display_name(cols[2].strip())
        hue = hues.setdefault(name, (len(hues) * 0.6180339887498949) % 1.0)
        r, g, b = (int(round(c * 255)) for c in colorsys.hsv_to_rgb(hue, 0.55, 0.95))
        lines.append(f'{idx:>5} {r:>4} {g:>4} {b:>4}        1  1  0    "{name}"')
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def _convert(tar_path, progress_dialog=None):
    target_dir = _target_dir()
    os.makedirs(target_dir, exist_ok=True)
    entry = ATLASES[ATLAS_ID]
    if progress_dialog is not None:
        progress_dialog.setLabelText("Converting NMT macaque atlas…")
        QApplication.processEvents()

    with tarfile.open(tar_path, mode='r:gz') as tar:
        with tempfile.TemporaryDirectory() as extract_dir:
            for key, member in _NIFTI_MEMBERS.items():
                tar.extract(_TAR_PREFIX + member, path=extract_dir, filter='data')
                img = nib.load(os.path.join(extract_dir, _TAR_PREFIX + member))
                if key == 'atlas_volume':
                    # label ids go up to ~1825: keep them integer
                    img = nib.Nifti1Image(img.get_fdata().astype('int16'), img.affine, img.header)
                    img.set_data_dtype('int16')
                nib.save(img, os.path.join(target_dir, entry['files'][key]))
            key_text = tar.extractfile(_TAR_PREFIX + _LABELS_KEY_MEMBER).read().decode('utf-8')
            write_itk_snap_labels_from_arm_key(
                key_text, os.path.join(target_dir, entry['files']['atlas_labels']))


def ensure_nmt_atlas_available(parent_widget):
    """True once every file of ATLASES['macaque_nmt'] is present -- already,
    or after downloading (300 MB) and converting it now. False on failure or
    cancel (callers keep whichever atlas was active)."""
    if _converted_files_present():
        return True

    tmp_path = None
    dlg = None
    try:
        response = requests.get(NMT_BUNDLE_URL, stream=True, timeout=30)
        response.raise_for_status()
        total_bytes = int(response.headers.get('Content-Length', 0))

        dlg = QProgressDialog("Downloading NMT v2.1 macaque atlas (~300MB)…",
                              "Cancel", 0, 100, parent_widget)
        dlg.setWindowTitle("Downloading Atlas Files")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)

        fd, tmp_path = tempfile.mkstemp(suffix='.tgz')
        received = 0
        sha = hashlib.sha256()
        with os.fdopen(fd, 'wb') as f:
            for chunk in response.iter_content(chunk_size=_DOWNLOAD_CHUNK_BYTES):
                if not chunk:
                    continue
                f.write(chunk)
                sha.update(chunk)
                received += len(chunk)
                if total_bytes:
                    dlg.setValue(int(received / total_bytes * 100))
                QApplication.processEvents()
                if dlg.wasCanceled():
                    raise KeyboardInterrupt("Atlas download cancelled")
        dlg.setValue(100)
        if sha.hexdigest() != NMT_BUNDLE_SHA256:
            raise ValueError(
                "The downloaded NMT archive doesn't match the expected checksum "
                f"(got {sha.hexdigest()}). AFNI may have published a new version.")

        _convert(tmp_path, dlg)

    except KeyboardInterrupt:
        return False
    except Exception as exc:
        QMessageBox.critical(
            parent_widget, "Atlas download failed",
            f"Could not download/convert the NMT macaque atlas:\n{exc}")
        return False
    finally:
        if dlg is not None:
            dlg.close()
        if tmp_path is not None and os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not _converted_files_present():
        QMessageBox.critical(
            parent_widget, "Atlas download failed",
            "The NMT archive was downloaded and extracted, but the expected "
            f"files still aren't all present under {_target_dir()}.")
        return False
    return True
