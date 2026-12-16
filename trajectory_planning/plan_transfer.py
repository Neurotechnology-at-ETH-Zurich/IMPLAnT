# This Python file uses the following encoding: utf-8
"""Use a saved trajectory plan as the starting placement of a manual electrode
localization (trajectory_planning/manual_localization.py).

A plan comes from the subject database (plan_state.snapshot, saved while
planning) or from a trajectory report PDF's embedded JSON. Its points are
voxels of the volume it was made on -- the pre-surgery MRI or an atlas -- so
they are brought over through physical space:

  same scan                  -> only the voxel grid can differ
  another scan of the animal -> plan MRI -> atlas (that scan's registration)
                                -> target
  atlas plan                 -> atlas -> target
"""
import json
import os

import numpy as np
import SimpleITK as sitk

from core.manual_localization_output import mri_points_to_atlas
from mrid_utils.atlas_registry import (
    ATLASES, DEFAULT_ATLAS, check_registration_atlas, get_atlas_file_path)
from paths_config import _paths
from subject_db import app as subject_db_app
from trajectory_planning import plan_state
from trajectory_planning.mri_label_overlay import _indices_to_physical, _physical_to_indices


def session_of_mri(mri):
    """<session> of <session>/<folder>/<scan>.nii.gz."""
    return os.path.dirname(os.path.dirname(mri))


def transform_of_mri(mri):
    return os.path.join(session_of_mri(mri), 'registration', 'output_Composite.h5')


def registered_atlas(transform_path):
    """Atlas id a session was registered to, or None if it isn't recorded."""
    marker = os.path.join(os.path.dirname(transform_path), 'atlas_id.txt')
    try:
        with open(marker) as f:
            found = f.read().strip()
    except OSError:
        return None
    return found if found in ATLASES else None


class PlanSource:
    """A plan and the volume it was made on. `notes`: what the plan didn't
    contain, told to the user after placing it."""

    def __init__(self, state, mri=None, transform_path=None, atlas_id=DEFAULT_ATLAS,
                 atlas_space=False, label='', notes=()):
        self.state, self.mri, self.transform_path = state, mri, transform_path
        self.atlas_id, self.atlas_space = atlas_id, atlas_space
        self.label, self.notes = label, list(notes)
        self.neuropixels = None      # (part number, sites per shank, first site)


# ------------------------------------------------------------- database --
def usable(state):
    """A plan with at least one fully placed shank."""
    return bool(state.get('bregma') and state.get('lambda')) and any(
        s.get('insert') and s.get('deep') for s in state.get('shanks') or [])


def database_plans(subject=None):
    """Every saved trajectory plan with placed shanks, `subject`'s first,
    then newest first."""
    db = subject_db_app.get_db()
    if db is None:
        return []
    found = []
    for session in db.list_sessions(kinds=['trajectory']):
        entry = json.loads(session['entry_json'])
        for row in db.list_plan_states(session['id']):
            state = json.loads(row['state_json'])
            if not usable(state):
                continue
            code = session['subject_code'] or ''
            mine = bool(subject) and code.lower() == str(subject).lower()
            label = (f"{code + ': ' if code else ''}{session['label']}, "
                     f"{plan_state.describe(state)}, {row['updated_at'].replace('T', ' ')}")
            found.append((mine, row['updated_at'], PlanSource(
                state, mri=entry.get('path'), transform_path=entry.get('transform_path'),
                atlas_id=entry.get('atlas_id', DEFAULT_ATLAS),
                atlas_space=bool(entry.get('use_atlas_space')), label=label)))
    found.sort(key=lambda f: f[1], reverse=True)
    found.sort(key=lambda f: not f[0])
    return [f[2] for f in found]


# ------------------------------------------------------------------ PDF --
def read_report(path):
    """The JSON a trajectory report carries. Raises ValueError without one."""
    from pypdf import PdfReader
    try:
        raw = PdfReader(path).attachments["trajectory_planning_data.json"][0]
    except (KeyError, IndexError):
        raise ValueError("This PDF has no embedded trajectory data. Select a trajectory "
                         "report saved by IMPLAnT.")
    return json.loads(raw)


def report_mri(data, pdf_path, near=()):
    """Where the report's MRI is: (path, atlas id) with the atlas id set when
    the plan was made on that atlas, or (None, None) if it can't be found.
    Looks next to the PDF and at the paths in `near`."""
    name = data.get('mri_file') or ''
    for atlas_id, entry in ATLASES.items():
        template = entry['files'].get('atlas_template')
        if template and os.path.basename(template) == name:
            return get_atlas_file_path(_paths['atlas_folder'], entry, 'atlas_template'), atlas_id
    for path in [os.path.join(os.path.dirname(pdf_path), name), *near]:
        if path and os.path.basename(path) == name and os.path.exists(path):
            return path, None
    return None, None


def report_source(data, pdf_path, mri, atlas_id):
    """PlanSource of a report. `atlas_id`: set when `mri` is that atlas."""
    raw = data['raw']
    shanks, probes, has_dxf = [], [], False
    for key in sorted(data.get('shanks', {}), key=lambda k: int(k.rsplit('_', 1)[1])):
        shank = data['shanks'][key]
        shanks.append({'insert': [round(c) for c in shank['raw']['mri_insert']],
                       'deep': [round(c) for c in shank['raw']['mri_deep']],
                       'color': None, 'constraint': None})
        if shank.get('neuropixels'):
            sites = shank.get('neuropixels_sites') or {}
            probes.append((shank['neuropixels'], sites.get('count'), sites.get('first', 0)))
        has_dxf = has_dxf or bool(shank.get('dxf_file'))
    mode = 'neuropixels' if probes else 'custom' if has_dxf else 'uniform'
    notes = []
    if mode == 'custom':
        notes.append("The report doesn't contain the DXF shank geometry. Load it again with "
                     "\"Shank Geometry\" before saving.")
    elif mode == 'uniform':
        notes.append("The report doesn't contain the number of channels or their spacing. "
                     "Check both before saving.")
    state = {'version': plan_state.STATE_VERSION, 'mri_file': data.get('mri_file'),
             'mri_spacing': raw['mri_spacing'], 'stage': 'shanks',
             'bregma': [round(c) for c in raw['coords_bregma']],
             'lambda': [round(c) for c in raw['coords_lambda']],
             'misalignment_deg': 0.0, 'geometry_mode': mode, 'uniform': {},
             'probe_data': {}, 'shanks': shanks}
    atlas_space, transform = atlas_id is not None, None
    if not atlas_space:
        transform = transform_of_mri(mri)
        atlas_id = registered_atlas(transform) or DEFAULT_ATLAS
    source = PlanSource(state, mri=mri, transform_path=transform, atlas_id=atlas_id,
                        atlas_space=atlas_space, label=os.path.basename(pdf_path), notes=notes)
    if probes:
        source.neuropixels = probes[0]
    return source


# ------------------------------------------------------------- transfer --
def plan_grid(source):
    """Image whose voxels the plan's points are: the volume as the planner
    showed it (RAS, at the plan's spacing)."""
    spacing = [float(s) for s in source.state['mri_spacing']]
    stem = source.mri[:-len('.nii.gz')]
    um = max(spacing) * 1000
    for path in (f"{stem}_resampled{um:.10g}um.nii.gz", f"{stem}_resampled{round(um)}um.nii.gz",
                 f"{stem}_resampled.nii.gz", source.mri):
        if os.path.exists(path):
            img = sitk.DICOMOrient(sitk.ReadImage(path), 'RAS')
            if np.allclose(img.GetSpacing(), spacing, rtol=1e-3):
                return img
    if not os.path.exists(source.mri):
        raise ValueError(f"The image this plan was made on no longer exists:\n{source.mri}")
    # its resampled copy is gone: same orientation and corner, other step
    base = sitk.DICOMOrient(sitk.ReadImage(source.mri), 'RAS')
    size = [max(1, int(round(n * a / b))) for n, a, b in
            zip(base.GetSize(), base.GetSpacing(), spacing)]
    img = sitk.Image(size, sitk.sitkUInt8)
    img.SetSpacing(spacing)
    img.SetOrigin(base.GetOrigin())
    img.SetDirection(base.GetDirection())
    return img


def _same_file(a, b):
    return bool(a) and bool(b) and os.path.realpath(a) == os.path.realpath(b)


def same_volume(source, tp):
    """The plan was made on the volume that's open in tp."""
    if source.atlas_space or tp.use_atlas_space:
        return (source.atlas_space and bool(tp.use_atlas_space)
                and source.atlas_id == tp.active_atlas_id)
    return _same_file(source.mri, tp.MW.data_pre_resampled)


def transfer_points(source, tp, points):
    """Plan voxels (n, 3) -> voxels of the volume open in tp."""
    grid = plan_grid(source)
    points = np.asarray(points, dtype=float)
    target = tp.movingImg_resampled
    if same_volume(source, tp):
        return np.round(_physical_to_indices(target, _indices_to_physical(grid, points))).astype(int)
    if source.atlas_id != tp.active_atlas_id:
        raise ValueError(
            f"This plan uses {ATLASES[source.atlas_id]['display_name']}, but "
            f"{ATLASES[tp.active_atlas_id]['display_name']} is selected here. "
            "Select the plan's atlas to start from it.")
    if source.atlas_space:
        atlas = _physical_to_indices(tp.fixedImg, _indices_to_physical(grid, points))
    else:
        if not source.transform_path or not os.path.exists(source.transform_path):
            raise ValueError("The scan this plan was made on isn't registered to an atlas, so the "
                             "plan can't be transferred.")
        folder = os.path.dirname(source.transform_path)
        check_registration_atlas(folder, source.atlas_id)
        mri_25um = source.mri[:-len('.nii.gz')] + '_resampled.nii.gz'
        if not os.path.exists(mri_25um):
            raise ValueError(f"The registered copy of the plan's scan is missing:\n{mri_25um}")
        atlas = mri_points_to_atlas(points, grid, sitk.ReadImage(mri_25um), folder)
    atlas = np.clip(np.round(atlas), 0, np.array(tp.fixedImg.GetSize()) - 1).astype(int)
    return np.array([tp.atlas_to_mri_coordinates([int(c) for c in p]) for p in atlas])


def transferred_state(source, tp):
    """The plan as a plan_state for tp: its shanks and probe geometry, with
    the open volume's own bregma/lambda. Reads files; no Qt."""
    state = source.state
    kept = [i for i, s in enumerate(state.get('shanks') or []) if s.get('insert') and s.get('deep')]
    shanks = [state['shanks'][i] for i in kept]
    if not shanks:
        raise ValueError("This plan has no shank with both an insertion and a deepest point.")
    flat = [p for s in shanks for p in (s['insert'], s['deep'])]
    moved = transfer_points(source, tp, flat)
    size = np.array(tp.movingImg_resampled.GetSize())
    if np.any(moved < 0) or np.any(moved >= size):
        raise ValueError("The plan's shanks lie outside this image.")
    probe = {str(new): state['probe_data'][str(old)] for new, old in enumerate(kept)
             if str(old) in (state.get('probe_data') or {})}
    return dict(
        state, stage='shanks', misalignment_deg=0.0, probe_data=probe,
        mri_file=os.path.basename(tp.MW.data_pre_resampled),
        mri_spacing=[float(s) for s in tp.movingImg_resampled.GetSpacing()],
        bregma=[int(c) for c in tp.movingidx_bregma],
        **{'lambda': [int(c) for c in tp.movingidx_lambda]},
        shanks=[dict(s, insert=[int(c) for c in moved[2 * i]],
                     deep=[int(c) for c in moved[2 * i + 1]], constraint=None)
                for i, s in enumerate(shanks)])
