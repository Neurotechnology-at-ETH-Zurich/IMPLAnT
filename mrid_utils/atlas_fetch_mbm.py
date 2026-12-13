# This Python file uses the following encoding: utf-8
"""Fetch + one-time conversion of the Marmoset Brain Mapping v3 template
(mrid_utils/atlas_registry.py's "marmoset_mbm" entry) into the file layout
every other atlas uses under atlas_folder/<subfolder>/.

Source: AFNI's mirror MBMv3_dist.tgz (afni.nimh.nih.gov, 250 MB, inspected
2026-12-12). The project's own site only offers password-protected
OneDrive/Baidu links. Everything used here is on one RAS grid, 0.2 mm,
147 x 200 x 135, in stereotaxic orientation: Liu et al. 2021 set the
origin at ear-bar zero (midline, centre of the ear bars, in the plane of
the ear bars and eye bars), so the NIfTI origin is EBZ.

- template_T2w_brain.nii.gz             skull-stripped T2w population template
- mask_brain.nii.gz                     its brain mask
- atlas_MBM_cortex_vPaxinos.nii.gz      cortex only: 116 Paxinos areas
  (+ atlas_MBM_cortex_vPaxinos.txt      id, abbreviation, colour;
     atlas_MBM_cortex_vPaxinos_long.txt id, abbreviation, full name)
- segmentation_six_types_seg.nii.gz     tissue classes

MBM v3 has no subcortical label volume. Subcortical regions come from SAM,
the Subcortical Atlas of the Marmoset (Saleem et al. 2024; AFNI's
SAM_marmoset_subcortical_dist.tgz, 20 MB: 249 regions of the basal
ganglia, thalamus, hippocampus, brainstem and cerebellum on an ex-vivo T2
template, 0.15 mm, in its own space). It is brought into MBM space here,
at conversion time: SAM_T2_template is registered to the MBM T2w template
with ANTs (SyN; ~10 s) and the labels follow (nearest label), clipped to
the MBM brain mask. AFNI also ships a ready-made SAM->MBM warp, but it is
295 MB in AFNI's own format. SAM ids are stored + SAM_ID_OFFSET.

Label priority per voxel: Paxinos cortex area, else SAM region, else the
MBM tissue class ("subcortical gray matter", "white matter", ...; ids
201-206), so hovering never says nothing inside the brain.

Licences: MBM v3 paper CC BY-NC-ND 4.0; the digital Paxinos labels
CC BY-SA 4.0 (Marmoset Brain Architecture Project, via Liu et al. 2018).
Cite Liu et al. 2021 (NeuroImage 226:117620), Liu et al. 2018
(NeuroImage 169:106-116) and Saleem et al. 2024 (SAM, Cerebral Cortex);
see atlas_registry.py.
"""
import colorsys
import os
import tarfile
import tempfile

import nibabel as nib
import numpy as np
from PySide6.QtWidgets import QApplication

from paths_config import _paths
from mrid_utils import atlas_download
from mrid_utils.atlas_registry import ATLASES

ATLAS_ID = "marmoset_mbm"
MBM_BUNDLE_URL = "https://afni.nimh.nih.gov/pub/dist/atlases/marmoset/MBM_Marmoset/MBMv3_dist.tgz"
MBM_BUNDLE_SHA256 = "6cb04daab11e8c4100e7effe55556fe9b0f7cbc5a720b5ebbcd17f0dd3f7597c"
_TAR_PREFIX = "MBMv3_dist/"
SAM_BUNDLE_URL = "https://afni.nimh.nih.gov/pub/dist/atlases/marmoset/SAM_Marmoset/SAM_marmoset_subcortical_dist.tgz"
SAM_BUNDLE_SHA256 = "f9b255f9ea1cbcbc31d7c3088af3a7b6f9813d2155aab35dfafac8bdfcb2260a"
_SAM_PREFIX = "SAM_marmoset_subcortical_dist/"
_SAM_TEMPLATE = 'SAM_T2_template.nii.gz'
_SAM_LABELS = 'SAMv1.0.nii.gz'
_SAM_TABLE = 'SAM_labels.txt'
SAM_ID_OFFSET = 1000   # SAM ids go up to 531

# Registry file key -> member copied as is
_COPIED = {
    'atlas_template': 'template_T2w_brain.nii.gz',
    'atlas_mask': 'mask_brain.nii.gz',
}
_CORTEX = 'atlas_MBM_cortex_vPaxinos.nii.gz'
_CORTEX_TABLE = 'atlas_MBM_cortex_vPaxinos.txt'
_CORTEX_LONG = 'atlas_MBM_cortex_vPaxinos_long.txt'
_TISSUE = 'segmentation_six_types_seg.nii.gz'

# segmentation_six_types classes -> (label id, name, colour)
TISSUE_LABELS = {
    1: (201, "cortex (no area assigned)", (200, 200, 200)),
    2: (202, "subcortical gray matter", (150, 120, 90)),
    3: (203, "white matter", (235, 235, 210)),
    4: (204, "CSF / ventricles", (60, 90, 160)),
    5: (205, "blood vessel", (170, 40, 40)),
    6: (206, "other", (110, 110, 110)),
}


def _target_dir():
    return os.path.join(_paths['atlas_folder'], ATLASES[ATLAS_ID]['subfolder'])


def _converted_files_present():
    entry = ATLASES[ATLAS_ID]
    return all(os.path.exists(os.path.join(_target_dir(), filename))
               for filename in entry['files'].values())


def cortex_names(table_text, long_text):
    """{id: (display name, (r, g, b))} for the Paxinos cortex areas that
    exist (the table's 'dummylabelNN' placeholders are skipped). Display
    name: 'primary visual cortex (V1)' -- the long name with its
    abbreviation, or just the abbreviation if it has no long name."""
    long_names = {}
    for line in long_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit():
            long_names[int(parts[0])] = (parts[1], parts[2].strip())
    out = {}
    for line in table_text.splitlines():
        parts = line.split()
        if len(parts) < 5 or not parts[0].isdigit():
            continue
        idx, abbr = int(parts[0]), parts[1]
        if idx == 0 or abbr.startswith('dummylabel'):
            continue
        rgb = tuple(int(v) for v in parts[2:5])
        full = long_names.get(idx, (abbr, ''))[1]
        name = f"{full} ({abbr})" if full else abbr
        out[idx] = (name.replace('"', "'"), rgb)
    return out


def sam_names(table_text):
    """SAM_labels.txt ('id  abbr  full name') -> {id + SAM_ID_OFFSET:
    ('CA1 subfield of hippocampus (CA1)', colour)}; generated colours."""
    out = {}
    for line in table_text.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or int(parts[0]) == 0:
            continue
        idx, abbr, full = int(parts[0]), parts[1], parts[2].strip()
        hue = (len(out) * 0.6180339887498949) % 1.0
        rgb = tuple(int(round(c * 255)) for c in colorsys.hsv_to_rgb(hue, 0.5, 0.9))
        out[idx + SAM_ID_OFFSET] = (f"{full} ({abbr})".replace('"', "'"), rgb)
    return out


def sam_to_mbm(sam_template, sam_labels, mbm_template, mbm_mask, workdir):
    """SAM's labels resampled onto the MBM grid: SAM_T2_template registered
    to the (masked) MBM T2w template with ANTs SyN, labels carried by the
    same transform (nearest label), clipped to the MBM brain mask. Paths
    in, int array (MBM grid, SAM ids) out."""
    import ants
    fixed = ants.image_read(mbm_template) * ants.image_read(mbm_mask)
    moving = ants.image_read(sam_template)
    reg = ants.registration(fixed, moving, type_of_transform='SyN',
                            random_seed=1, outprefix=os.path.join(workdir, 'sam2mbm_'))
    warped = ants.apply_transforms(fixed, ants.image_read(sam_labels),
                                   reg['fwdtransforms'], interpolator='genericLabel')
    mask = ants.image_read(mbm_mask).numpy() > 0
    return np.where(mask, np.rint(warped.numpy()), 0).astype(np.int32)


def combine_labels(cortex, tissue, mask, sam=None):
    """Per voxel: Paxinos cortical area, else SAM region (+ SAM_ID_OFFSET),
    else, inside the brain mask, the tissue class id (TISSUE_LABELS).
    int16."""
    out = cortex.astype(np.int16)
    if sam is not None:
        take = (out == 0) & (sam > 0)
        out[take] = (sam[take] + SAM_ID_OFFSET).astype(np.int16)
    fill = (out == 0) & mask
    for cls, (idx, _name, _rgb) in TISSUE_LABELS.items():
        out[fill & (tissue == cls)] = idx
    return out


def write_itk_snap_labels(names, path):
    lines = [
        "################################################",
        "# ITK-SnAP Label Description File",
        "# MBM v3 marmoset: Paxinos cortex + SAM subcortex + tissue classes",
        "# IDX   -R-  -G-  -B-  -A--  VIS MSH  LABEL",
        "################################################",
        '    0     0    0    0        0  0  0    "Clear Label"',
    ]
    for idx, (name, (r, g, b)) in sorted(names.items()):
        lines.append(f'{idx:>5} {r:>4} {g:>4} {b:>4}        1  1  0    "{name}"')
    with open(path, 'w') as f:
        f.write('\n'.join(lines) + '\n')


def _convert(tar_paths, progress_dialog=None):
    """tar_paths: (MBMv3_dist.tgz, SAM_marmoset_subcortical_dist.tgz)."""
    tar_path, sam_tar_path = tar_paths
    target_dir = _target_dir()
    os.makedirs(target_dir, exist_ok=True)
    files = ATLASES[ATLAS_ID]['files']
    if progress_dialog is not None:
        progress_dialog.setLabelText("Converting MBM marmoset atlas…")
        QApplication.processEvents()

    with tarfile.open(tar_path, mode='r:gz') as tar, \
            tempfile.TemporaryDirectory() as extract_dir:
        def load(member):
            tar.extract(_TAR_PREFIX + member, path=extract_dir, filter='data')
            return nib.load(os.path.join(extract_dir, _TAR_PREFIX + member))

        def text(member):
            return tar.extractfile(_TAR_PREFIX + member).read().decode('utf-8', 'replace')

        for key, member in _COPIED.items():
            img = load(member)
            nib.save(img, os.path.join(target_dir, files[key]))
            if key == 'atlas_template':
                # the template is small (0.2 mm), so it doubles as the
                # registration template, like a same-grid pair
                nib.save(img, os.path.join(target_dir, files['registration_template']))
            else:
                nib.save(img, os.path.join(target_dir, files['registration_mask']))

        cortex_img = load(_CORTEX)
        mask = np.asanyarray(load(_COPIED['atlas_mask']).dataobj) > 0
        tissue = np.rint(np.asanyarray(load(_TISSUE).dataobj)).astype(np.int16)

        if progress_dialog is not None:
            progress_dialog.setLabelText("Aligning SAM subcortical atlas to MBM…")
            QApplication.processEvents()
        with tarfile.open(sam_tar_path, mode='r:gz') as sam_tar:
            for member in (_SAM_TEMPLATE, _SAM_LABELS):
                sam_tar.extract(_SAM_PREFIX + member, path=extract_dir, filter='data')
            sam_table = sam_tar.extractfile(_SAM_PREFIX + _SAM_TABLE).read().decode('utf-8', 'replace')
        sam = sam_to_mbm(os.path.join(extract_dir, _SAM_PREFIX + _SAM_TEMPLATE),
                         os.path.join(extract_dir, _SAM_PREFIX + _SAM_LABELS),
                         os.path.join(target_dir, files['atlas_template']),
                         os.path.join(target_dir, files['atlas_mask']), extract_dir)
        labels = combine_labels(np.asanyarray(cortex_img.dataobj), tissue, mask, sam)
        out = nib.Nifti1Image(labels, cortex_img.affine, cortex_img.header)
        out.set_data_dtype('int16')
        nib.save(out, os.path.join(target_dir, files['atlas_volume']))

        names = cortex_names(text(_CORTEX_TABLE), text(_CORTEX_LONG))
        names.update(sam_names(sam_table))
        # ids used in SAMv1.0.nii.gz but in neither SAM table (92 and 99,
        # small, among the amygdala nuclei): a neutral name, not a guess
        for idx in np.unique(labels):
            if idx > SAM_ID_OFFSET and int(idx) not in names:
                names[int(idx)] = (f"unlisted SAM region {int(idx) - SAM_ID_OFFSET}", (128, 128, 128))
        names.update({idx: (name, rgb) for idx, name, rgb in TISSUE_LABELS.values()})
        write_itk_snap_labels(names, os.path.join(target_dir, files['atlas_labels']))


def ensure_mbm_atlas_available(parent_widget):
    """True once every file of ATLASES['marmoset_mbm'] is present -- already,
    or after downloading MBM v3 (250 MB) + SAM (20 MB) and converting them
    now. False on failure or cancel (callers keep whichever atlas was
    active)."""
    return atlas_download.fetch_and_convert(
        parent_widget,
        downloads=[(MBM_BUNDLE_URL, MBM_BUNDLE_SHA256), (SAM_BUNDLE_URL, SAM_BUNDLE_SHA256)],
        what="MBM v3 + SAM marmoset atlas", size_text="270MB", convert=_convert,
        files_present=_converted_files_present, target_dir=_target_dir())
