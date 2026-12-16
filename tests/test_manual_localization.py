# This Python file uses the following encoding: utf-8
"""Manual electrode localization: channel files, plan transfer, tab 3 entry
points. Runs on a small made-up atlas; no window is shown and nothing outside
tmp_path is written."""
import json
import os
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import SimpleITK as sitk

from core import manual_localization_output as output
from mrid_utils import atlas_registry
from paths_config import _paths

LABELS = """# label file
0 0 0 0 0 0 0 "Clear Label"
1 255 0 0 1 1 1 "Upper"
700 0 255 0 1 1 1 "Lower"
"""


def _write(array_zyx, path, spacing=0.1, direction=(-1, 0, 0, 0, -1, 0, 0, 0, 1), origin=(3, 2, -1)):
    img = sitk.GetImageFromArray(array_zyx)
    img.SetSpacing([spacing] * 3)
    img.SetDirection([float(d) for d in direction])
    img.SetOrigin([float(o) for o in origin])
    sitk.WriteImage(img, str(path))
    return img


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    """40x44x48 atlas: Lower below z=24, Upper above, clear outside 4..36."""
    folder = tmp_path / 'atlas'
    folder.mkdir()
    labels = np.zeros((48, 44, 40), dtype=np.int16)
    labels[4:24, 4:40, 4:36] = 700
    labels[24:44, 4:40, 4:36] = 1
    img = _write(labels, folder / 'labels.nii.gz')
    _write(labels.astype(np.float32), folder / 'template.nii.gz')
    (folder / 'labels.label').write_text(LABELS)
    entry = dict(atlas_registry.ATLASES['macaque_nmt'], subfolder=None, has_dwi=False,
                 display_name='Toy', bregma_coords=[20, 22, 40], lambda_coords=[20, 12, 40],
                 files={'atlas_volume': 'labels.nii.gz', 'atlas_labels': 'labels.label',
                        'atlas_template': 'template.nii.gz'})
    monkeypatch.setitem(atlas_registry.ATLASES, 'toy', entry)
    monkeypatch.setitem(_paths, 'atlas_folder', str(folder))
    return SimpleNamespace(img=img, labels=labels, folder=folder,
                           template=str(folder / 'template.nii.gz'))


@pytest.fixture
def scan(atlas, tmp_path):
    """A 'registered' scan: the atlas moved by a known transform."""
    session = tmp_path / 'DATA' / 'sub-A1' / 'ses-post'
    (session / 'anat').mkdir(parents=True)
    reg = session / 'registration'
    reg.mkdir()
    t = sitk.Euler3DTransform()
    t.SetRotation(0.05, -0.04, 0.03)
    t.SetTranslation((1.0, -0.5, 0.7))
    sitk.WriteTransform(t, str(reg / 'output_Composite.h5'))
    mri = session / 'anat' / 'sub-A1_T2w.nii.gz'
    grid = _write(np.zeros((260, 260, 260), np.uint8), session / 'anat' / 'sub-A1_T2w_resampled.nii.gz',
                  spacing=0.025, direction=(1, 0, 0, 0, 1, 0, 0, 0, 1), origin=(-1.5, -3.5, -1))
    _write(np.zeros((65, 65, 65), np.uint8), mri, spacing=0.1,
           direction=(1, 0, 0, 0, 1, 0, 0, 0, 1), origin=(-1.5, -3.5, -1))
    fixed = np.stack(np.meshgrid(np.arange(40), np.arange(44), np.arange(48), indexing='ij'),
                     -1).reshape(-1, 3)
    moving = np.array([grid.TransformPhysicalPointToIndex(t.TransformPoint(
        atlas.img.TransformIndexToPhysicalPoint([int(c) for c in p]))) for p in fixed[::1]])
    np.save(reg / 'fixed_img-indeces.npy', fixed)
    np.save(reg / 'moving_img_resampled25um-indeces.npy', moving)
    atlas_registry.record_registration_atlas(str(reg), 'toy')
    return SimpleNamespace(session=str(session), reg=str(reg), mri=str(mri), grid=grid, t=t,
                           path25=str(session / 'anat' / 'sub-A1_T2w_resampled.nii.gz'))


def _to_scan(scan, atlas, display, voxel):
    phys = scan.t.TransformPoint(atlas.img.TransformContinuousIndexToPhysicalPoint(
        [float(c) for c in voxel]))
    return np.array(display.TransformPhysicalPointToContinuousIndex(phys))


def _read(path):
    return pd.read_excel(path)


# deepest first, atlas voxels
SHANK = np.array([[20, 22, z] for z in range(10, 40, 2)], dtype=float)


# ------------------------------------------------------------- output ----
def test_inverse_without_lapack():
    from trajectory_planning.mri_label_overlay import _inverse_3x3
    a = np.random.default_rng(1).normal(size=(3, 3))
    assert np.allclose(_inverse_3x3(a) @ a, np.eye(3))


def test_atlas_shank_is_written_like_the_automatic_localization(atlas, tmp_path, qapp):
    # shown as RAS at another spacing, as the planner does
    ras = sitk.DICOMOrient(atlas.img, 'RAS')
    shown = [ras.TransformPhysicalPointToContinuousIndex(
        atlas.img.TransformContinuousIndexToPhysicalPoint(list(p))) for p in SHANK]
    shank = {'points': shown, 'insert': shown[-1], 'deep': shown[0]}
    prepared = output.prepare_atlas([shank], ras, 'toy')
    files, backup = output.save(str(tmp_path), prepared, 'toy', {'space': 'atlas'})
    assert backup is None
    df = _read(files[0])
    assert list(df.columns) == ['Channel ID', 'Channel', 'Channel Label', 'Atlas x', 'Atlas y', 'Atlas z']
    # shallowest row first; Channel ID 0 is the deepest
    assert df['Channel ID'].tolist() == list(range(14, -1, -1))
    assert np.array_equal(df[['Atlas x', 'Atlas y', 'Atlas z']].values, SHANK[::-1])
    assert df['Channel Label'].tolist() == ['Upper'] * 8 + ['Lower'] * 7
    assert set(df['Channel']) == {1, 700}


def test_mri_shank_goes_through_the_registration(atlas, scan, qapp, tmp_path):
    display = sitk.DICOMOrient(sitk.ReadImage(scan.mri), 'RAS')
    shown = [_to_scan(scan, atlas, display, p) for p in SHANK]
    prepared = output.prepare_mri([{'points': shown, 'insert': shown[-1], 'deep': shown[0]}],
                                  display, scan.path25, scan.reg, 'toy')
    files, _ = output.save(scan.session, prepared, 'toy', {'space': 'mri'})
    got = _read(files[0])[['Atlas x', 'Atlas y', 'Atlas z']].values[::-1]
    assert np.abs(got - SHANK).max() <= 1


def test_another_scan_of_the_session_is_refused(atlas, scan):
    other = sitk.Image(scan.grid)
    other.SetOrigin([0.5, -2.0, 0.0])
    with pytest.raises(ValueError, match="different MRI scan"):
        output.check_correspondence(scan.reg, other, atlas.img)


def test_wrong_atlas_is_refused(scan):
    with pytest.raises(ValueError, match="registered against"):
        output.prepare_mri([], None, scan.path25, scan.reg, 'macaque_nmt')


def test_cropped_table_gives_the_same_neighbours(scan):
    from scipy.spatial import cKDTree
    moving = np.load(os.path.join(scan.reg, 'moving_img_resampled25um-indeces.npy'))
    points = moving[[5000, 30000, 70000]] + 0.3
    near, _ = output.nearest_pairs(points, scan.reg)
    assert len(near) < len(moving)
    assert np.allclose(cKDTree(near).query(points, k=20)[0], cKDTree(moving).query(points, k=20)[0])
    far = [[5000, 5000, 5000]]        # outside the table altogether
    assert len(output.nearest_pairs(far, scan.reg)[0]) == len(moving)


def test_row_order():
    assert output.row_order([0, 100, 50]).tolist() == [1, 2, 0]
    # the recording's group decides, also when it uses only some contacts
    assert output.row_order([0, 100, 50], [7, 8, 9], [9, 7]).tolist() == [2, 0]
    # unknown channels in the group: back to depth
    assert output.row_order([0, 100, 50], [7, 8, 9], [1, 2, 3]).tolist() == [1, 2, 0]


def test_group_problems():
    assert output.group_problems([2], None) == []
    assert output.group_problems([2, 2], [[0, 1], [2, 3]]) == []
    assert len(output.group_problems([2, 3], [[0, 1]])) == 1
    assert "has 3 channels" in output.group_problems([3], [[0, 1]])[0]


def test_existing_result_is_moved_not_deleted(atlas, tmp_path, qapp):
    shank = {'points': SHANK, 'ends': SHANK[[-1, 0]], 'moving': SHANK.astype(int),
             'fixed': SHANK.astype(int)}
    old = tmp_path / 'analysed' / 'trio'
    old.mkdir(parents=True)
    (old / 'gaussian_centers_3D.npy').write_bytes(b'x')
    (tmp_path / 'analysed' / 'atlas-regions.nii.gz').write_bytes(b'x')
    _, backup = output.save(str(tmp_path), [shank, shank], 'toy', {})
    assert sorted(os.listdir(tmp_path / 'analysed')) == ['manual_localization.json', 'shank_00', 'shank_01']
    assert sorted(os.listdir(backup)) == ['atlas-regions.nii.gz', 'trio']
    assert not os.path.exists(tmp_path / '.manual_localization_tmp')
    # what the ephys tab reads
    from ephys.mrid_info import MRIDInfo
    tags, ends, first, _ = MRIDInfo.get_mrid_tag(str(tmp_path), 1)
    assert tags == ['shank_00', 'shank_01'] and first == 'shank_01'
    assert ends[0][0].tolist() == SHANK[-1].tolist() and ends[0][1].tolist() == SHANK[0].tolist()


def test_failed_save_keeps_the_old_result(atlas, tmp_path, monkeypatch):
    old = tmp_path / 'analysed' / 'trio'
    old.mkdir(parents=True)
    monkeypatch.setattr(output, 'write_channel_files',
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom')))
    with pytest.raises(RuntimeError):
        output.save(str(tmp_path), [], 'toy', {})
    assert os.listdir(tmp_path / 'analysed') == ['trio']
    assert sorted(os.listdir(tmp_path)) == ['analysed', 'atlas']


def test_recordings_and_groups(tmp_path):
    rec = tmp_path / 'ephys' / 'rec1'
    rec.mkdir(parents=True)
    (rec / 'a.xml').write_text(
        '<p><anatomicalDescription><channelGroups><group><channel skip="0">3</channel>'
        '<channel skip="1">1</channel></group></channelGroups></anatomicalDescription>'
        '<spikeDetection><channelGroups><group/></channelGroups></spikeDetection></p>')
    assert output.session_recordings(str(tmp_path)) == []      # no .dat
    (rec / 'a.dat').write_bytes(b'')
    assert output.session_recordings(str(tmp_path)) == [str(rec / 'a.xml')]
    assert output.channel_groups(str(rec / 'a.xml')) == [[3, 1]]


# ------------------------------------------------------- plan transfer ----
def _planner(atlas, scan=None):
    """The parts of a planner plan_transfer needs, without a window."""
    from trajectory_planning.coord_transform import CoordTransform
    tp = CoordTransform()
    tp.active_atlas_id, tp.use_atlas_space = 'toy', scan is None
    tp.fixedImg = atlas.img
    path = scan.mri if scan else atlas.template
    tp.movingImg = sitk.ReadImage(path)
    tp.movingImg_resampled = sitk.DICOMOrient(tp.movingImg, 'RAS')
    tp.transform_moving2fixed = scan.t if scan else sitk.Transform(3, sitk.sitkIdentity)
    tp.MW = SimpleNamespace(data_pre_resampled=path)
    tp.movingidx_bregma = tp.atlas_to_mri_coordinates([20, 22, 40])
    tp.movingidx_lambda = tp.atlas_to_mri_coordinates([20, 12, 40])
    return tp


def _plan(insert, deep, spacing=0.1, **extra):
    return dict({'version': 1, 'mri_spacing': [spacing] * 3, 'stage': 'shanks', 'bregma': [1, 1, 1],
                 'lambda': [1, 2, 1], 'geometry_mode': 'uniform', 'uniform': {'channels': 16},
                 'probe_data': {}, 'shanks': [{'insert': None, 'deep': None},
                                              {'insert': insert, 'deep': deep, 'color': 3}]}, **extra)


def test_atlas_plan_lands_on_the_scan(atlas, scan):
    from trajectory_planning.plan_transfer import PlanSource, transferred_state
    tp = _planner(atlas, scan)
    ras = sitk.DICOMOrient(sitk.ReadImage(atlas.template), 'RAS')

    def shown(p):
        return list(ras.TransformPhysicalPointToIndex(atlas.img.TransformIndexToPhysicalPoint(p)))
    source = PlanSource(_plan(shown([20, 22, 38]), shown([20, 22, 10])), mri=atlas.template,
                        atlas_id='toy', atlas_space=True)
    state = transferred_state(source, tp)
    assert len(state['shanks']) == 1                 # the unplaced one is dropped
    for key, voxel in (('insert', [20, 22, 38]), ('deep', [20, 22, 10])):
        assert np.abs(state['shanks'][0][key] - _to_scan(
            scan, atlas, tp.movingImg_resampled, voxel)).max() <= 1
    assert state['bregma'] == list(tp.movingidx_bregma)
    assert state['uniform'] == {'channels': 16} and state['shanks'][0]['color'] == 3


def test_scan_plan_lands_on_the_atlas(atlas, scan):
    from trajectory_planning.plan_transfer import PlanSource, transferred_state
    tp = _planner(atlas)
    display = sitk.DICOMOrient(sitk.ReadImage(scan.mri), 'RAS')
    ins, deep = ([int(round(c)) for c in _to_scan(scan, atlas, display, v)]
                 for v in ([20, 22, 38], [20, 22, 10]))
    source = PlanSource(_plan(ins, deep), mri=scan.mri, atlas_id='toy',
                        transform_path=os.path.join(scan.reg, 'output_Composite.h5'))
    state = transferred_state(source, tp)
    back = [atlas.img.TransformPhysicalPointToIndex(tp.movingImg_resampled.TransformIndexToPhysicalPoint(
        state['shanks'][0][k])) for k in ('insert', 'deep')]
    assert np.abs(np.array(back) - [[20, 22, 38], [20, 22, 10]]).max() <= 1


def test_same_scan_at_another_spacing_only_rescales(atlas, scan):
    from trajectory_planning.plan_transfer import PlanSource, transferred_state
    tp = _planner(atlas, scan)
    # the 50 um copy isn't on disk: the grid is rebuilt from the scan
    source = PlanSource(_plan([60, 60, 80], [60, 60, 20], spacing=0.05), mri=scan.mri, atlas_id='toy')
    state = transferred_state(source, tp)
    assert state['shanks'][0]['insert'] == [30, 30, 40] and state['shanks'][0]['deep'] == [30, 30, 10]


def test_plan_of_another_atlas_is_refused(atlas, scan):
    from trajectory_planning.plan_transfer import PlanSource, transferred_state
    source = PlanSource(_plan([1, 1, 2], [1, 1, 1]), mri=atlas.template, atlas_id='macaque_nmt',
                        atlas_space=True)
    with pytest.raises(ValueError, match="Select the plan's atlas"):
        transferred_state(source, _planner(atlas, scan))


def test_plan_from_report_pdf(atlas, tmp_path):
    from pypdf import PdfWriter
    from trajectory_planning import plan_transfer
    data = {'mri_file': 'template.nii.gz',
            'raw': {'coords_bregma': [1.0, 2.0, 3.0], 'coords_lambda': [1.0, 1.0, 3.0],
                    'mri_spacing': [0.1] * 3},
            'shanks': {'shank_1': {'raw': {'mri_insert': [5.0, 5.0, 9.0], 'mri_deep': [5.0, 5.0, 2.0]},
                                   'neuropixels': 'NP1010', 'neuropixels_sites': {'count': 384, 'first': 0}}}}
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.add_attachment('trajectory_planning_data.json', json.dumps(data))
    pdf = str(tmp_path / 'plan.pdf')
    writer.write(pdf)
    read = plan_transfer.read_report(pdf)
    mri, atlas_id = plan_transfer.report_mri(read, pdf)
    assert (mri, atlas_id) == (atlas.template, 'toy')
    source = plan_transfer.report_source(read, pdf, mri, atlas_id)
    assert source.atlas_space and source.neuropixels == ('NP1010', 384, 0)
    assert source.state['shanks'][0]['deep'] == [5, 5, 2] and plan_transfer.usable(source.state)
    blank = PdfWriter()
    blank.add_blank_page(100, 100)
    blank.write(str(tmp_path / 'blank.pdf'))
    with pytest.raises(ValueError, match="no embedded"):
        plan_transfer.read_report(str(tmp_path / 'blank.pdf'))


def test_database_plans_puts_the_subject_first():
    from subject_db import app as subject_db_app
    from trajectory_planning.plan_transfer import database_plans
    db = subject_db_app.get_db()
    for sub in ('A1', 'B2'):
        sid = db.record_session('trajectory', {'path': f'/d/sub-{sub}/ses-1/anat/x.nii.gz', 'atlas_id': 'toy'})
        db.save_plan_state(sid, _plan([1, 1, 2], [1, 1, 1]))
    sid = db.record_session('trajectory', {'path': '/d/sub-C3/ses-1/anat/x.nii.gz'})
    db.save_plan_state(sid, dict(_plan(None, None)))            # nothing placed
    assert [p.mri.split('/')[2] for p in database_plans('A1')] == ['sub-A1', 'sub-B2']


# ------------------------------------------------------------- planner ----
def _bare(**attrs):
    from trajectory_planning.manual_localization import ManualLocalization
    tp = ManualLocalization.__new__(ManualLocalization)
    tp.__dict__.update(dict(dfx_shank_data={}, dfx_xml_groups=None, shank_geometry_mode='uniform'), **attrs)
    return tp


def _combo(n):
    return SimpleNamespace(comboBox_Shanks=SimpleNamespace(count=lambda: n, itemData=lambda i: i))


def test_collect_orders_channels_by_the_recording(qapp):
    points = np.array([[0, 0, 0], [0, 0, 2], [0, 0, 1]], dtype=float)
    data = {'geometry': np.array([[0, 0], [0, 200], [0, 100]]), 'channels': np.array([12, 10, 11])}
    tp = _bare(ui=_combo(1), channel_points={0: points}, dfx_shank_data={0: data},
               mri_insert={0: [0, 0, 5]}, mri_deep={0: [0, 0, 0]})
    assert tp.collect()[0]['points'][:, 2].tolist() == [0, 1, 2]                 # by depth
    assert tp.collect([[12, 10, 11]])[0]['points'][:, 2].tolist() == [1, 2, 0]   # group, reversed
    # default numbering says nothing about the recording
    data['channels'] = np.arange(3)
    assert tp.collect([[2, 0, 1]])[0]['points'][:, 2].tolist() == [0, 1, 2]


def test_save_asks_for_missing_points(qapp, monkeypatch):
    from trajectory_planning import manual_localization as ml
    said = []
    monkeypatch.setattr(ml.QMessageBox, 'warning', lambda *a: said.append(a[2]))
    tp = _bare(ui=_combo(2), MW=None, mri_insert={0: [1, 1, 1], 1: None}, mri_deep={0: [0, 0, 0], 1: None},
               channel_points={0: [1], 1: []})
    tp.enter_insertion_refinement_page()
    assert 'shank(s): 2' in said[0]


def test_insertion_point_at_the_cursor_unless_snapped():
    tp = _bare(snap_insertion=False, LoadMRI=SimpleNamespace(slice_indices={0: [3, 2, 1]}))
    assert tp.get_point_at_edge(None, 'coronal') == [1, 2, 3]
    tp.snap_insertion = True
    mask = np.zeros((10, 5, 5), np.uint8)
    mask[8, 2, 1] = 1
    assert list(tp.get_point_at_edge(mask, 'coronal')) == [1, 2, 8]


def test_placement_never_overwrites_the_trajectory_plan(tmp_path):
    from subject_db import app as subject_db_app
    from trajectory_planning import plan_state
    db = subject_db_app.get_db()
    mri, session = '/d/sub-A1/ses-1/anat/x.nii.gz', '/d/sub-A1/ses-1'
    plan = db.record_session('trajectory', {'path': mri})
    mine = db.record_session('manual_localization', {'path': session})
    mw = SimpleNamespace(data_pre_resampled=mri)
    assert plan_state._session_id(SimpleNamespace(MW=mw)) == plan
    assert plan_state._session_id(_bare(MW=mw, session_key=session)) == mine


# ----------------------------------------------------------- tab 3, ephys --
def test_setup_dialog(mw, scan, monkeypatch, tmp_path):
    from trajectory_planning.manual_localization import SetupDialog
    dlg = SetupDialog(mw)
    assert dlg.problem() == "Select the MRI."
    dlg.edit_mri.setText(scan.mri)
    dlg._mri_changed()
    assert dlg.atlas_id() == 'toy' and dlg.problem() is None       # read from the registration
    entry = dlg.entry()
    assert entry['path'] == scan.session and not entry['use_atlas_space'] and entry['spacing'] == 0.05
    dlg._select_atlas('whs_sd_rat')
    assert "registered against" in dlg.problem()
    dlg._select_atlas('toy')
    dlg.radio_atlas.setChecked(True)
    dlg.edit_session.setText('')
    assert "session folder" in dlg.problem()
    dlg.edit_session.setText(str(tmp_path))
    entry = dlg.entry()
    assert entry['mri'].endswith('template.nii.gz') and entry['spacing'] is None
    assert entry['transform_path'] is None and entry['path'] == str(tmp_path)


def test_manual_localization_belongs_to_tab_3(mw):
    nav = mw.process_nav
    mw.LoadMRI = SimpleNamespace(TrajPlanning=SimpleNamespace(session_kind='manual_localization'))
    try:
        assert nav.is_loaded('localization') and not nav.is_loaded('trajectory')
        calls = []
        mw._open_new_session = lambda kind: calls.append(('new', kind))
        mw.load_previous_session = lambda kinds=None, is_4d=None: calls.append(('recent', kinds))
        for choice in ('manual', 'recent'):
            nav.ask_session = lambda key, c=choice: c
            nav._on_clicked('localization', via_peer=True)
        assert calls == [('new', 'manual_localization'), ('recent', ['mri', 'manual_localization'])]
    finally:
        mw.LoadMRI = None


def test_reopening_checks_the_files(mw, scan, monkeypatch):
    import main_window
    started, said = [], []
    mw._start_manual_localization = lambda entry, plan=None: started.append(entry)
    monkeypatch.setattr(main_window.atlas_switch, 'ensure_atlas_files_available', lambda *a: True)
    monkeypatch.setattr(main_window.QMessageBox, 'warning', lambda *a: said.append(a[2]))
    entry = {'path': scan.session, 'mri': scan.mri, 'atlas_id': 'toy', 'spacing': 0.05,
             'transform_path': os.path.join(scan.reg, 'output_Composite.h5'), 'use_atlas_space': False}
    mw._restore_session_entry('manual_localization', entry)
    assert started == [entry] and not said
    mw._restore_session_entry('manual_localization', dict(entry, transform_path='/gone.h5'))
    assert len(started) == 1 and 'Registration transform' in said[0]


def test_ephys_uses_the_localizations_atlas(tmp_path, monkeypatch):
    from ephys import init_ephys
    monkeypatch.setitem(_paths, 'active_atlas', 'whs_sd_rat')
    monkeypatch.setattr(init_ephys.InitEphys, '_atlas_switch', None)
    monkeypatch.setattr(init_ephys, 'switch_active_atlas',
                        lambda atlas_id, mw: _paths.update(active_atlas=atlas_id) or True)
    marked, plain = tmp_path / 'marked', tmp_path / 'plain'
    (marked / 'analysed').mkdir(parents=True)
    plain.mkdir()
    (marked / 'analysed' / output.MARKER).write_text('{"atlas_id": "macaque_nmt"}')

    def open_session(path):
        ephys = init_ephys.InitEphys.__new__(init_ephys.InitEphys)
        ephys.session_path, ephys.MW = str(path), None
        ephys._use_localization_atlas()
        return _paths['active_atlas']
    assert open_session(plain) == 'whs_sd_rat'
    assert open_session(marked) == 'macaque_nmt'
    assert open_session(plain) == 'whs_sd_rat'                      # given back
    open_session(marked)
    _paths['active_atlas'] = 'marmoset_mbm'                         # the user's own choice
    assert open_session(plain) == 'marmoset_mbm'


def test_region_file_is_cut_from_the_active_atlas(atlas, tmp_path):
    from ephys.atlas_region_worker import _do_create_atlas_region_file
    tag = tmp_path / 's' / 'analysed' / 'shank_00'
    tag.mkdir(parents=True)
    pd.DataFrame([{'Channel ID': 0, 'Channel': 700, 'Channel Label': 'Lower', 'Atlas x': 1,
                   'Atlas y': 1, 'Atlas z': 1}]).to_excel(tag / output.CHANNEL_FILE, index=False)
    _do_create_atlas_region_file({'session_path': str(tmp_path / 's'), 'mrid': 'shank_00', 'force': False,
                                  'atlas_volume': str(atlas.folder / 'labels.nii.gz')})
    got = sitk.GetArrayFromImage(sitk.ReadImage(str(tmp_path / 's' / 'analysed' / 'atlas-regions.nii.gz')))
    assert set(np.unique(got)) == {0, 700}
