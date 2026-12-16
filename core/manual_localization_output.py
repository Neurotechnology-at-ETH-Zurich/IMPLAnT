# This Python file uses the following encoding: utf-8
"""What manual electrode localization saves (trajectory_planning/
manual_localization.py is the part the user sees).

The result is the automatic localization's: per shank
analysed/<shank>/channel_atlas_coordinates.xlsx, written by the same
mrid_utils/channel_mapper.map_channels_to_atlas, so the Electrophysiology tab
reads it without knowing the difference. Two things differ:

  * folders are shank_00, shank_01, ... and have no gaussian_centers_3D.npy,
    so ephys/mrid_info.py keeps them in name order (shank i <-> XML group i);
  * analysed/manual_localization.json says how it was made (atlas, space,
    points). ephys/init_ephys.py reads it to show the right atlas and to keep
    "Set Up Shank Regions" from overwriting real coordinates.

Nothing here touches Qt except save()'s last step: map_channels_to_atlas
draws the CA1 DWI plot in a QWidget, so write_channel_files belongs on the
GUI thread. prepare_* (the heavy reading) may run on any thread.
"""
import datetime
import glob
import json
import os
import shutil
import xml.etree.ElementTree as ET

import nibabel as nib
import numpy as np
import SimpleITK as sitk
from scipy.spatial import cKDTree

from mrid_utils import atlas_registry, channel_mapper, handlers
from paths_config import _paths
from trajectory_planning.mri_label_overlay import (
    _FIXED_IDX_FILENAME, _MOVING_IDX_RAW_FILENAME, _indices_to_physical, _physical_to_indices)

MARKER = 'manual_localization.json'
BACKUP_DIR = 'analysed_previous'
CHANNEL_FILE = 'channel_atlas_coordinates.xlsx'
REGION_FILE = 'atlas-regions.nii.gz'
_NEIGHBOURS = 20          # what map_channels_to_atlas looks at per channel
_CHUNK = 4_000_000        # rows of the correspondence files read at a time


# ---------------------------------------------------------------- atlas --
def load_atlas(atlas_id):
    """(labels xyz, label table, dwi xyz or None, CA1 region name), as the
    automatic localization loads them (get_atlas_points)."""
    entry = atlas_registry.ATLASES[atlas_id]
    folder = _paths['atlas_folder']
    atlas = np.asanyarray(nib.load(
        atlas_registry.get_atlas_file_path(folder, entry, 'atlas_volume')).dataobj)
    labels_path = atlas_registry.get_atlas_file_path(folder, entry, 'atlas_labels')
    if entry['label_format'] == 'whs_legacy':
        labels = handlers.read_whs_labels(labels_path)
    else:
        labels = handlers.read_itk_snap_labels(labels_path).rename(
            columns={'IDX': 'Labels', 'LABEL': 'Anatomical Regions'})[['Labels', 'Anatomical Regions']]
    dwi = None
    if entry['has_dwi']:
        dwi = nib.load(atlas_registry.get_atlas_file_path(folder, entry, 'atlas_dwi')).dataobj[:, :, :, 0]
    return atlas, labels, dwi, entry['ca1_region_name']


# ------------------------------------------------- MRI <-> atlas lookup --
def check_correspondence(registration_dir, mri_25um, atlas_img, samples=300, tolerance=3.0):
    """Raise ValueError if the registration's voxel table doesn't belong to
    this MRI: the table is plain array positions into the 25 um copy of the
    scan that was registered, so with another scan of the same session every
    channel would silently land in the wrong place. Compares some rows with
    the transform itself."""
    fixed = np.load(os.path.join(registration_dir, _FIXED_IDX_FILENAME), mmap_mode='r')
    moving = np.load(os.path.join(registration_dir, _MOVING_IDX_RAW_FILENAME), mmap_mode='r')
    rows = np.unique(np.linspace(0, len(fixed) - 1, samples).astype(int))
    transform = sitk.ReadTransform(os.path.join(registration_dir, 'output_Composite.h5'))
    phys = np.array([transform.TransformPoint([float(c) for c in p])
                     for p in _indices_to_physical(atlas_img, np.asarray(fixed[rows]))])
    off = np.abs(_physical_to_indices(mri_25um, phys) - np.asarray(moving[rows])).max(axis=1)
    if np.median(off) > tolerance:
        raise ValueError(
            "The registration in this session was made with a different MRI scan than the "
            "one selected. Select the scan that was registered to the atlas, or register "
            "this one (Atlas Registration).")


def nearest_pairs(points, registration_dir):
    """(moving, fixed): the rows of the registration's voxel table that can be
    among the nearest neighbours of `points` (xyz, 25 um MRI voxels). The full
    table has one row per atlas voxel (hundreds of millions), so only the part
    around the points is loaded; the margin grows until it is certain that no
    nearer row was left out."""
    fixed = np.load(os.path.join(registration_dir, _FIXED_IDX_FILENAME), mmap_mode='r')
    moving = np.load(os.path.join(registration_dir, _MOVING_IDX_RAW_FILENAME), mmap_mode='r')
    points = np.atleast_2d(np.asarray(points, dtype=float))
    for margin in (12, 48, None):
        if margin is None:
            return np.asarray(moving), np.asarray(fixed)
        lo, hi = points.min(axis=0) - margin, points.max(axis=0) + margin
        kept_m, kept_f = [], []
        for start in range(0, len(moving), _CHUNK):
            block = np.asarray(moving[start:start + _CHUNK])
            inside = np.all((block >= lo) & (block <= hi), axis=1)
            if inside.any():
                kept_m.append(block[inside])
                kept_f.append(np.asarray(fixed[start:start + _CHUNK])[inside])
        if not kept_m:
            continue
        near_m, near_f = np.concatenate(kept_m), np.concatenate(kept_f)
        if len(near_m) < _NEIGHBOURS:
            continue
        distance, _ = cKDTree(near_m).query(points, k=_NEIGHBOURS)
        if distance.max() <= margin:
            return near_m, near_f


def mri_points_to_atlas(display_points, display_img, mri_25um, registration_dir):
    """Voxels of the displayed MRI grid -> nearest atlas voxels (xyz)."""
    points = _physical_to_indices(mri_25um, _indices_to_physical(
        display_img, np.atleast_2d(np.asarray(display_points, dtype=float))))
    moving, fixed = nearest_pairs(points, registration_dir)
    return fixed[cKDTree(moving).query(points)[1]]


# -------------------------------------------------------- channel order --
def row_order(depth_um, channel_ids=None, group=None):
    """Contact index of each output row, top row first. Ephys pairs row i with
    channel i of the shank's XML group, so when the contacts' channel ids are
    known and cover the group, the group decides; otherwise contacts go from
    shallow to deep, the order the XML lists them in."""
    if group is not None and channel_ids is not None:
        where = {int(c): i for i, c in enumerate(channel_ids)}
        if len(where) == len(channel_ids) and all(int(c) in where for c in group):
            return np.array([where[int(c)] for c in group], dtype=int)
    depth = np.asarray(depth_um, dtype=float)
    return np.argsort(depth, kind='stable')[::-1]


def session_recordings(session_dir):
    """XML files of the session's recordings, laid out as the ephys tab
    expects: <session>/<folder>/<recording>/<name>.dat + .xml."""
    found = [p for p in glob.glob(os.path.join(glob.escape(session_dir), '*', '*', '*.xml'))
             if os.path.exists(p[:-4] + '.dat')]
    return sorted(found)


def channel_groups(xml_path):
    """The recording's channel groups, as EphysRecording.open_all_groups
    (not imported: it pulls in neo)."""
    root = ET.parse(xml_path).getroot()
    return [[int(ch.text) for ch in group.findall('channel')]
            for group in root.findall('.//anatomicalDescription/channelGroups/group')]


def group_problems(n_rows, groups):
    """Why the Electrophysiology tab couldn't show these shanks, as text
    lines. n_rows: channels per shank."""
    if not groups:
        return []
    out = []
    if len(n_rows) != len(groups):
        out.append(f"{len(n_rows)} shank(s) placed, but the recording has {len(groups)} "
                   "channel group(s).")
    for i, (n, group) in enumerate(zip(n_rows, groups)):
        if n != len(group):
            out.append(f"Shank {i + 1} has {n} channels, but group {i + 1} of the recording "
                       f"has {len(group)}.")
    return out


# ------------------------------------------------------------- prepare --
def prepare_mri(shanks, display_img, mri_25um_path, registration_dir, atlas_id):
    """Per shank the channel points and voxel table map_channels_to_atlas
    takes. shanks: [{'points': (n, 3) xyz display voxels, deepest first,
    'deep', 'insert'}]."""
    atlas_registry.check_registration_atlas(registration_dir, atlas_id)
    mri_25um = sitk.ReadImage(mri_25um_path)
    entry = atlas_registry.ATLASES[atlas_id]
    check_correspondence(registration_dir, mri_25um, sitk.ReadImage(
        atlas_registry.get_atlas_file_path(_paths['atlas_folder'], entry, 'atlas_volume')))
    out = []
    for shank in shanks:
        def to_grid(p):
            return _physical_to_indices(mri_25um, _indices_to_physical(
                display_img, np.atleast_2d(np.asarray(p, dtype=float))))
        points = to_grid(shank['points'])
        ends = to_grid([shank['insert'], shank['deep']])
        moving, fixed = nearest_pairs(np.vstack([points, ends]), registration_dir)
        out.append({'points': points, 'ends': ends, 'moving': moving, 'fixed': fixed})
    return out


def prepare_atlas(shanks, display_img, atlas_id):
    """The same for shanks placed on the atlas itself: the table is just the
    atlas voxels around each shank, each paired with itself."""
    entry = atlas_registry.ATLASES[atlas_id]
    atlas_img = sitk.ReadImage(
        atlas_registry.get_atlas_file_path(_paths['atlas_folder'], entry, 'atlas_volume'))
    size = np.array(atlas_img.GetSize())
    out = []
    for shank in shanks:
        def to_grid(p):
            return _physical_to_indices(atlas_img, _indices_to_physical(
                display_img, np.atleast_2d(np.asarray(p, dtype=float))))
        points = to_grid(shank['points'])
        ends = to_grid([shank['insert'], shank['deep']])
        near = set()
        steps = np.arange(-3, 4)
        ball = np.stack(np.meshgrid(steps, steps, steps, indexing='ij'), axis=-1).reshape(-1, 3)
        for p in np.vstack([points, ends]):
            base = np.clip(np.round(p), 0, size - 1).astype(int)
            near.update(map(tuple, np.clip(base + ball, 0, size - 1)))
        table = np.array(sorted(near), dtype=np.int64)
        out.append({'points': points, 'ends': ends, 'moving': table, 'fixed': table})
    return out


# --------------------------------------------------------------- write --
def write_channel_files(folder, prepared, atlas_id, atlas_data=None):
    """Write <folder>/shank_XX/channel_atlas_coordinates.xlsx for every
    prepared shank. Returns the region names per shank, deepest first."""
    atlas, labels, dwi, ca1 = atlas_data or load_atlas(atlas_id)
    regions = []
    for i, shank in enumerate(prepared):
        tag = os.path.join(folder, f"shank_{i:02d}")
        os.makedirs(tag, exist_ok=True)
        _, names, *_ = channel_mapper.map_channels_to_atlas(
            shank['points'], shank['ends'], shank['moving'], shank['fixed'], tag,
            atlas, labels, dwi, ca1_region_name=ca1)
        regions.append(names)
    return regions


def existing_results(session_dir):
    """Names in analysed/ that a new localization would replace."""
    analysed = os.path.join(session_dir, 'analysed')
    if not os.path.isdir(analysed):
        return []
    return sorted(e.name for e in os.scandir(analysed)
                  if e.is_dir() or e.name in (MARKER, REGION_FILE))


def save(session_dir, prepared, atlas_id, info, atlas_data=None):
    """Write the whole result into session_dir/analysed. What was there (ephys
    treats every folder in analysed/ as a shank) moves to
    analysed_previous/<time>/. Everything is written aside first, so a failure
    leaves the old result in place. Returns (channel files, backup folder or
    None)."""
    analysed = os.path.join(session_dir, 'analysed')
    staging = os.path.join(session_dir, '.manual_localization_tmp')
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    try:
        regions = write_channel_files(staging, prepared, atlas_id, atlas_data)
        marker = dict(info, version=1, atlas_id=atlas_id,
                      created=datetime.datetime.now().isoformat(timespec='seconds'),
                      n_shanks=len(prepared), channels=[len(r) for r in regions])
        with open(os.path.join(staging, MARKER), 'w') as f:
            json.dump(marker, f, indent=2)

        backup = None
        old = existing_results(session_dir)
        if old:
            stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
            backup = os.path.join(session_dir, BACKUP_DIR, stamp)
            os.makedirs(backup)
            for name in old:
                shutil.move(os.path.join(analysed, name), os.path.join(backup, name))
        os.makedirs(analysed, exist_ok=True)
        for name in sorted(os.listdir(staging)):
            shutil.move(os.path.join(staging, name), os.path.join(analysed, name))
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    files = [os.path.join(analysed, f"shank_{i:02d}", CHANNEL_FILE) for i in range(len(prepared))]
    return files, backup


def read_marker(session_dir):
    """The manual localization's description, or None if the session's
    channel map wasn't made that way."""
    try:
        with open(os.path.join(session_dir, 'analysed', MARKER)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None
