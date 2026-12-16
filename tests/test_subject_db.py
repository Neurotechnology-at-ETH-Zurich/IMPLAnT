"""The subject database (subject_db/db.py): plain sqlite, no Qt."""
import os

import pytest

from subject_db.db import ImplantDB, session_from_path, subject_from_path


@pytest.fixture
def db(tmp_path):
    d = ImplantDB(str(tmp_path / 'implant.db'))
    yield d
    d.close()


def _touch(path, data=b'x'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)
    return str(path)


def test_subject_and_session_from_path():
    p = '/D/sub-A1/ses-pre/anat/sub-A1_ses-pre_acq-T2-ind_1.nii.gz'
    assert subject_from_path(p) == 'A1' and session_from_path(p) == 'ses-pre'
    assert subject_from_path('/D/sub-rEO_10/ses-x/anat/sub-rEO_10_ses-x_T2w.nii.gz') == 'rEO_10'
    assert subject_from_path('/no/subject/here.nii') is None


def test_subjects_and_experiments(db):
    a = db.ensure_subject('sub-A1')
    assert db.ensure_subject('a1') == a                      # prefix and case don't matter
    db.update_subject(a, species='rat', notes='left hemisphere')
    db.set_subject_experiments(a, ['Chronic implant', 'Optogenetics'])
    db.ensure_subject('B2')
    assert db.subject_experiments(a) == ['Chronic implant', 'Optogenetics']
    rows = db.list_subjects(experiment='Optogenetics')
    assert [r['code'] for r in rows] == ['A1'] and rows[0]['species'] == 'rat'
    assert [r['code'] for r in db.list_subjects(search='hemis')] == ['A1']


def test_scan_root_and_relink(db, tmp_path):
    data = tmp_path / 'DATA'
    mri = _touch(data / 'sub-A1/ses-pre/anat/sub-A1_ses-pre_T2w-ind_1.nii.gz')
    _touch(data / 'sub-A1/ses-pre/anat/sub-A1_ses-pre_T2w-ind_1_resampled.nii.gz')
    _touch(data / 'sub-A1/ses-pre/registration/output_Composite.h5')
    _touch(data / 'sub-A1/ses-post/ephys/rec1/rec1.dat')
    _touch(data / 'sub-A1/ses-pre/anat/notes.txt')                 # not indexed
    _touch(data / 'sub-B2/ses-1/anat/sub-B2_ses-1_T2w.nii')
    assert db.scan_root(str(data)) == {'subjects': 2, 'files': 5}
    a = db.subject_by_code('A1')['id']
    roles = {(f['session_label'], f['role']) for f in db.list_files(a)}
    assert roles == {('ses-pre', 'mri'), ('ses-pre', 'mri_derived'),
                     ('ses-pre', 'registration_transform'), ('ses-post', 'ephys_recording')}
    # stored relative to the root: moving the whole folder needs one relink
    moved = tmp_path / 'moved'
    os.rename(data, moved)
    f = db.list_files(a, role='mri')[0]
    assert not os.path.exists(db.resolve(f))
    db.relink_root(db.list_roots()[0]['id'], str(moved))
    assert db.resolve(f) == mri.replace(str(data), str(moved)) and os.path.exists(db.resolve(f))
    assert db.scan_root(str(moved))['files'] == 5                  # rescanning doesn't duplicate
    assert len(db.list_files()) == 5


def test_user_located_file_and_locate_moved(db, tmp_path):
    histo = _touch(tmp_path / 'scans' / 'A1_slide3.tif', b'12345')
    fid = db.add_file(histo, 'histology', subject='A1')
    row = db.list_files(db.subject_by_code('A1')['id'])[0]
    assert row['root_id'] is None and db.resolve(row) == histo and row['size'] == 5
    newdir = tmp_path / 'archive' / 'x'
    os.makedirs(newdir)
    os.rename(histo, newdir / 'A1_slide3.tif')
    assert db.locate_moved(fid, [str(tmp_path / 'archive')]) == str(newdir / 'A1_slide3.tif')


def test_sessions_and_operations(db, tmp_path):
    mri = _touch(tmp_path / 'sub-A1/ses-pre/anat/sub-A1_T2w.nii.gz')
    entry = {'path': mri, 'another': None, 'spacing': 0.025, 'transform_path': 't.h5',
             'atlas_id': 'whs_sd_rat', 'use_atlas_space': False, 'timestamp': 'ignored'}
    sid = db.record_session('trajectory', entry)
    assert db.record_session('trajectory', entry) == sid           # reopening touches it
    s = db.list_sessions(kinds=['trajectory'])[0]
    assert s['subject_code'] == 'A1' and 'timestamp' not in s['entry_json']
    assert [f['role'] for f in db.list_files(s['subject_id'])] == ['mri']
    op = db.start_operation('trajectory_setup', session_id=sid, params={'spacing': 0.025})
    pdf = _touch(tmp_path / 'sub-A1/ses-pre/anat/sub-A1-trajectory_planning.pdf')
    db.finish_operation(op, 'done', outputs=[(pdf, 'trajectory_plan')])
    ops = db.list_operations(subject_id=s['subject_id'])
    assert ops[0]['status'] == 'done' and ops[0]['subject_code'] == 'A1'
    assert db.list_files(s['subject_id'], role='trajectory_plan')[0]['operation_id'] == op
    db.record_session('samri', {'animal_id': 'C3', 'raw_base_samri': '/raw/'})
    assert db.subject_by_code('C3') is not None


def test_running_operations_from_a_previous_run_are_marked_interrupted(tmp_path):
    import subject_db.db as dbmod
    d = ImplantDB(str(tmp_path / 'i.db'))
    op = d.start_operation('atlas_registration', subject='A1')
    d.conn.execute("UPDATE operations SET started_at='2000-01-01T00:00:00' WHERE id=?", (op,))
    d.conn.commit(); d.close()
    d = ImplantDB(str(tmp_path / 'i.db'))
    assert d.list_operations()[0]['status'] == 'interrupted'
    d.close()


def test_import_session_history(db):
    n = db.import_session_history({'mri': [{'path': '/D/sub-A1/ses-1/anat/a.nii', 'is_4d': False,
                                            'timestamp': '2026-01-02T03:04:05'}],
                                   'samri': [{'animal_id': 'B2', 'raw_base_samri': '/r/',
                                              'timestamp': '2026-02-01T00:00:00'}]})
    assert n == 2
    rows = db.list_sessions()
    assert [r['kind'] for r in rows] == ['samri', 'mri']
    assert rows[1]['last_opened_at'] == '2026-01-02T03:04:05'


def test_main_window_records_sessions_and_dialog_resumes(mw, tmp_path, monkeypatch):
    """_save_session_state (every opened file/registration) lands in the
    database by subject; the dialog's Resume reopens through the app's own
    _restore_session_entry; worker tracking records the operation."""
    import main_window
    from PySide6.QtCore import QObject, Signal
    from subject_db import app as subject_db_app
    from subject_db import subjects_dialog
    monkeypatch.setattr(main_window, '_session_state_path', str(tmp_path / 'last_session.json'))
    mri = _touch(tmp_path / 'DATA/sub-A1/ses-pre/anat/sub-A1_ses-pre_T2w.nii.gz')
    mw._save_session_state('mri', path=mri, is_4d=False)
    db = subject_db_app.get_db()
    s = db.list_sessions()[0]
    assert s['subject_code'] == 'A1' and s['kind'] == 'mri'
    assert mw._db_session_id == s['id'] and subject_db_app.current_subject(mw) == 'A1'

    class Worker(QObject):
        done, failed, cancelled = Signal(), Signal(str), Signal()
    w = Worker()
    subject_db_app.track(mw, w, 'gaussian_analysis', params={'password': 'x', 'roi': 3})
    w.failed.emit('Traceback...\nValueError: bad roi')
    op = db.list_operations()[0]
    assert (op['status'], op['subject_code'], op['session_id']) == ('failed', 'A1', s['id'])
    assert 'password' not in op['params_json'] and 'bad roi' in op['message']

    calls = []
    monkeypatch.setattr(mw, '_restore_session_entry', lambda kind, entry: calls.append((kind, entry)))
    dlg = subjects_dialog.SubjectsDialog(mw)
    assert dlg.subjects.rowCount() == 1 and dlg.label_code.text() == 'sub-A1'
    assert dlg.operations.rowCount() == 1 and dlg.files.rowCount() == 1
    dlg.sessions.selectRow(0)
    dlg._resume()
    assert calls == [('mri', {'path': mri, 'is_4d': False})]


def test_plan_states_keep_latest_and_round_trip_probe_geometry(tmp_path):
    """Trajectory plans autosave under their work session (newest first,
    pruned); a DXF/Neuropixels shank's numpy geometry survives the JSON."""
    import json
    import numpy as np
    from subject_db import db as dbmod
    from trajectory_planning import plan_state
    d = dbmod.ImplantDB(str(tmp_path / 'p.db'))
    sid = d.record_session('trajectory', {'path': '/x/sub-A1/ses-pre/anat/t2.nii.gz'})
    assert d.session_id_for('trajectory', '/x/sub-A1/ses-pre/anat/t2.nii.gz') == sid
    probe = {0: {'geometry': np.arange(6.0).reshape(3, 2), 'channels': np.arange(3),
                 'neuropixels_sites': (3, 0), 'result': {'Bent_Stop': np.ones((3, 2))}}}
    state = {'mri_file': 't2.nii.gz', 'stage': 'shanks', 'geometry_mode': 'custom',
             'probe_data': plan_state._enc(probe),
             'shanks': [{'insert': [1, 2, 3], 'deep': [1, 2, 9]}, {'insert': None, 'deep': None}]}
    pid = d.save_plan_state(sid, json.loads(json.dumps(state)))
    assert d.save_plan_state(sid, dict(state, stage='bregma'), pid) == pid   # same plan updated
    for _ in range(dbmod.PLANS_KEPT_PER_SESSION + 3):
        d.save_plan_state(sid, state)
    assert len(d.list_plan_states(sid)) == dbmod.PLANS_KEPT_PER_SESSION
    row = d.latest_plan_state(sid)
    assert row['n_shanks'] == 2 and d.list_sessions()[0]['plan_shanks'] == 2
    back = plan_state._dec(json.loads(row['state_json'])['probe_data'])
    assert np.array_equal(back['0']['geometry'], probe[0]['geometry'])
    assert back['0']['channels'].dtype == probe[0]['channels'].dtype
    assert plan_state.describe(state) == "1 of 2 shanks placed (DXF design)"
    d.delete_session(sid)                                   # plans go with their session
    assert d.conn.execute('SELECT count(*) FROM plan_states').fetchone()[0] == 0


def test_v1_database_upgrades_to_plan_states(tmp_path):
    import sqlite3
    from subject_db import db as dbmod
    p = str(tmp_path / 'old.db')
    c = sqlite3.connect(p); c.executescript(dbmod._SCHEMA); c.execute('PRAGMA user_version = 1'); c.close()
    d = dbmod.ImplantDB(p)
    assert d.conn.execute('PRAGMA user_version').fetchone()[0] == dbmod.SCHEMA_VERSION
    assert d.latest_plan_state(1) is None
