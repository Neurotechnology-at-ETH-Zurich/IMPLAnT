# This Python file uses the following encoding: utf-8
"""IMPLAnT's subject database (SQLite, standard library only, no Qt).

What it holds:

- subjects: one row per animal ("A1" for the sub-A1 folders), with species/
  strain/sex/notes, and the experiment types it goes through
  (experiment_types + subject_experiments, many-to-many).
- data_roots + files: where a subject's data is. A file under a known data
  root (the DATA folder, the raw Bruker folder, a lab share...) is stored
  relative to that root, so when the drive moves (/Volumes/lab -> /mnt/lab)
  one relink of the root fixes every file under it. Files outside any root
  are stored with their absolute path. Size and mtime are kept to re-find a
  moved file (locate_moved). Files come from scan_root() -- the
  sub-<id>/ses-<x>/{anat,registration,ephys,analysed} layout -- or from the
  user ("this file is that subject's MRI"), or from the app's own outputs.
- work_sessions: what the user opened (MRI, ephys recording, atlas
  registration, trajectory planning, surgery plan), with the exact recipe
  the app uses to reopen it (MainWindow._restore_session_entry), so work can
  be resumed later. Superset of last_session.json, which keeps only 10 per
  kind.
- operations: the processes IMPLAnT ran (fetch, registration, bias
  correction, trajectory setup/plan, electrode localization, ripple
  detection...): status, parameters, timing, error, linked to the subject
  and the work session.

The image volumes themselves stay files: the database stores paths, never
array data.
"""
import datetime
import json
import os
import re
import sqlite3

SCHEMA_VERSION = 2

FILE_ROLES = {
    'raw_bruker': "Raw scanner data (Bruker)",
    'mri': "MRI image",
    'mri_derived': "Derived MRI (resampled, mask, segmentation…)",
    'registration_transform': "Atlas registration transform",
    'trajectory_plan': "Trajectory plan (PDF)",
    'electrode_design': "Electrode design (DXF/XML)",
    'ephys_recording': "Ephys recording (.dat)",
    'channel_map': "Channel → atlas map",
    'analysis_output': "Analysis output",
    'histology': "Histology",
    'other': "Other",
}

SESSION_KINDS = {
    'mri': "MRI", 'ephys': "Ephys", 'samri': "Atlas Registration",
    'trajectory': "Trajectory Planning", 'overlay': "Overlay Image", 'surgery': "Surgery",
    'manual_localization': "Manual Localization",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS subjects (
    id          INTEGER PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    species     TEXT NOT NULL DEFAULT '',
    strain      TEXT NOT NULL DEFAULT '',
    sex         TEXT NOT NULL DEFAULT '',
    notes       TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS experiment_types (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS subject_experiments (
    subject_id          INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    experiment_type_id  INTEGER NOT NULL REFERENCES experiment_types(id) ON DELETE CASCADE,
    PRIMARY KEY (subject_id, experiment_type_id)
);
CREATE TABLE IF NOT EXISTS data_roots (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    path  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS work_sessions (
    id              INTEGER PRIMARY KEY,
    subject_id      INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    kind            TEXT NOT NULL,
    dedup_key       TEXT NOT NULL,
    entry_json      TEXT NOT NULL,
    label           TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    last_opened_at  TEXT NOT NULL,
    UNIQUE (kind, dedup_key)
);
CREATE TABLE IF NOT EXISTS operations (
    id           INTEGER PRIMARY KEY,
    subject_id   INTEGER REFERENCES subjects(id) ON DELETE SET NULL,
    session_id   INTEGER REFERENCES work_sessions(id) ON DELETE SET NULL,
    name         TEXT NOT NULL,
    status       TEXT NOT NULL,          -- running / done / failed / cancelled / interrupted
    params_json  TEXT NOT NULL DEFAULT '{}',
    message      TEXT NOT NULL DEFAULT '',
    started_at   TEXT NOT NULL,
    finished_at  TEXT
);
CREATE TABLE IF NOT EXISTS files (
    id            INTEGER PRIMARY KEY,
    subject_id    INTEGER REFERENCES subjects(id) ON DELETE CASCADE,
    session_label TEXT NOT NULL DEFAULT '',     -- "ses-pre", the BIDS session folder
    role          TEXT NOT NULL,
    root_id       INTEGER REFERENCES data_roots(id) ON DELETE RESTRICT,
    path          TEXT NOT NULL,                -- relative to the root, else absolute
    size          INTEGER,
    mtime         REAL,
    source        TEXT NOT NULL DEFAULT 'user', -- scan / user / app
    operation_id  INTEGER REFERENCES operations(id) ON DELETE SET NULL,
    notes         TEXT NOT NULL DEFAULT '',
    added_at      TEXT NOT NULL,
    UNIQUE (root_id, path)
);
CREATE INDEX IF NOT EXISTS idx_files_subject ON files(subject_id);
CREATE INDEX IF NOT EXISTS idx_ops_subject ON operations(subject_id);
CREATE INDEX IF NOT EXISTS idx_sessions_subject ON work_sessions(subject_id);
"""

# v2: trajectory plans as you work on them (trajectory_planning/plan_state.py),
# so reopening the MRI can pick the plan up where it was left
_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS plan_states (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES work_sessions(id) ON DELETE CASCADE,
    mri_file    TEXT NOT NULL DEFAULT '',
    n_shanks    INTEGER NOT NULL DEFAULT 0,
    state_json  TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plans_session ON plan_states(session_id);
"""

PLANS_KEPT_PER_SESSION = 20

_SUBJECT_RE = re.compile(r'(?:^|[\\/_])sub-([A-Za-z0-9]+(?:[A-Za-z0-9]|_(?![A-Za-z]+-))*)')
_SESSION_RE = re.compile(r'(?:^|[\\/_])(ses-[A-Za-z0-9]+)')


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


def subject_from_path(path):
    """'A1' from .../sub-A1/ses-pre/anat/sub-A1_ses-pre_T2w.nii.gz, or None.
    An underscore inside the id (sub-rEO_10) is kept unless the next part is
    a BIDS "_key-" entity."""
    if not path:
        return None
    m = _SUBJECT_RE.search(str(path))
    return m.group(1) if m else None


def session_from_path(path):
    m = _SESSION_RE.search(str(path or ''))
    return m.group(1) if m else ''


def normalise_code(code):
    code = (code or '').strip()
    return code[4:] if code.lower().startswith('sub-') else code


def _role_for(rel_parts, name):
    """File role from its place in the sub-<id>/ses-<x>/... layout (or None:
    not worth indexing)."""
    lower = name.lower()
    parts = [p.lower() for p in rel_parts]
    if lower == 'output_composite.h5':
        return 'registration_transform'
    if lower.endswith('trajectory_planning.pdf'):
        return 'trajectory_plan'
    if lower.endswith('.dat'):
        return 'ephys_recording'
    if lower == 'channel_atlas_coordinates.xlsx':
        return 'channel_map'
    if lower.endswith(('.nii', '.nii.gz')):
        if 'analysed' in parts:
            return 'analysis_output'
        derived = ('_resampled', '-mask', '-segmentation', '-anat.', 'aligned_to', 'heatmap')
        return 'mri_derived' if any(d in lower for d in derived) else 'mri'
    if lower.endswith(('.dxf',)):
        return 'electrode_design'
    return None


class ImplantDB:
    def __init__(self, path):
        self.path = path
        if path != ':memory:':
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('PRAGMA foreign_keys = ON')
        self._migrate()

    def close(self):
        self.conn.close()

    def _migrate(self):
        version = self.conn.execute('PRAGMA user_version').fetchone()[0]
        if version < 1:
            self.conn.executescript(_SCHEMA)
        if version < 2:
            self.conn.executescript(_SCHEMA_V2)
        if version < SCHEMA_VERSION:
            with self.conn:
                self.conn.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        # an app that quit mid-process left 'running' rows behind
        with self.conn:
            self.conn.execute(
                "UPDATE operations SET status='interrupted', finished_at=? "
                "WHERE status='running' AND started_at < ?",
                (now(), _process_start))

    # ------------------------------------------------------------ subjects --
    def ensure_subject(self, code):
        """Id of subject `code` (a 'sub-' prefix is dropped), created if new."""
        code = normalise_code(code)
        if not code:
            return None
        row = self.conn.execute('SELECT id FROM subjects WHERE code=?', (code,)).fetchone()
        if row:
            return row['id']
        with self.conn:
            cur = self.conn.execute('INSERT INTO subjects (code, created_at) VALUES (?, ?)',
                                    (code, now()))
        return cur.lastrowid

    def get_subject(self, subject_id):
        return self.conn.execute('SELECT * FROM subjects WHERE id=?', (subject_id,)).fetchone()

    def subject_by_code(self, code):
        return self.conn.execute('SELECT * FROM subjects WHERE code=?',
                                 (normalise_code(code),)).fetchone()

    def update_subject(self, subject_id, **fields):
        allowed = {k: v for k, v in fields.items() if k in ('species', 'strain', 'sex', 'notes')}
        if not allowed:
            return
        sets = ', '.join(f'{k}=?' for k in allowed)
        with self.conn:
            self.conn.execute(f'UPDATE subjects SET {sets} WHERE id=?',
                              (*allowed.values(), subject_id))

    def delete_subject(self, subject_id):
        with self.conn:
            self.conn.execute('DELETE FROM subjects WHERE id=?', (subject_id,))

    def list_subjects(self, search='', experiment=None):
        """Subjects with their experiment names and counts, newest activity first."""
        sql = """
            SELECT s.*,
              (SELECT group_concat(e.name, ', ') FROM subject_experiments se
                 JOIN experiment_types e ON e.id = se.experiment_type_id
                 WHERE se.subject_id = s.id) AS experiments,
              (SELECT count(*) FROM work_sessions w WHERE w.subject_id = s.id) AS n_sessions,
              (SELECT count(*) FROM operations o WHERE o.subject_id = s.id) AS n_operations,
              (SELECT count(*) FROM files f WHERE f.subject_id = s.id) AS n_files,
              max(s.created_at,
                  coalesce((SELECT max(last_opened_at) FROM work_sessions w WHERE w.subject_id = s.id), ''),
                  coalesce((SELECT max(started_at) FROM operations o WHERE o.subject_id = s.id), '')
              ) AS last_activity
            FROM subjects s WHERE 1=1"""
        args = []
        if search:
            sql += " AND (s.code LIKE ? OR s.species LIKE ? OR s.strain LIKE ? OR s.notes LIKE ?)"
            args += [f'%{search}%'] * 4
        if experiment:
            sql += (" AND s.id IN (SELECT se.subject_id FROM subject_experiments se"
                    " JOIN experiment_types e ON e.id = se.experiment_type_id WHERE e.name = ?)")
            args.append(experiment)
        sql += " ORDER BY last_activity DESC, s.code"
        return self.conn.execute(sql, args).fetchall()

    # ----------------------------------------------------- experiment types --
    def ensure_experiment_type(self, name, description=''):
        name = name.strip()
        row = self.conn.execute('SELECT id FROM experiment_types WHERE name=?', (name,)).fetchone()
        if row:
            return row['id']
        with self.conn:
            cur = self.conn.execute('INSERT INTO experiment_types (name, description) VALUES (?, ?)',
                                    (name, description))
        return cur.lastrowid

    def list_experiment_types(self):
        return self.conn.execute('SELECT * FROM experiment_types ORDER BY name').fetchall()

    def subject_experiments(self, subject_id):
        return [r['name'] for r in self.conn.execute(
            'SELECT e.name FROM subject_experiments se JOIN experiment_types e '
            'ON e.id = se.experiment_type_id WHERE se.subject_id=? ORDER BY e.name', (subject_id,))]

    def set_subject_experiments(self, subject_id, names):
        ids = [self.ensure_experiment_type(n) for n in names if n.strip()]
        with self.conn:
            self.conn.execute('DELETE FROM subject_experiments WHERE subject_id=?', (subject_id,))
            self.conn.executemany(
                'INSERT INTO subject_experiments (subject_id, experiment_type_id) VALUES (?, ?)',
                [(subject_id, i) for i in ids])

    # ---------------------------------------------------------- data roots --
    def add_root(self, name, path):
        path = os.path.abspath(path)
        row = self.conn.execute('SELECT id FROM data_roots WHERE path=?', (path,)).fetchone()
        if row:
            return row['id']
        base, n = name, 2
        while self.conn.execute('SELECT 1 FROM data_roots WHERE name=?', (name,)).fetchone():
            name, n = f'{base} {n}', n + 1
        with self.conn:
            cur = self.conn.execute('INSERT INTO data_roots (name, path) VALUES (?, ?)', (name, path))
        return cur.lastrowid

    def list_roots(self):
        return self.conn.execute('SELECT * FROM data_roots ORDER BY name').fetchall()

    def relink_root(self, root_id, new_path):
        """The root moved: every file under it follows."""
        with self.conn:
            self.conn.execute('UPDATE data_roots SET path=? WHERE id=?',
                              (os.path.abspath(new_path), root_id))

    def _split(self, path):
        """(root_id, stored path) for an absolute path: relative to the
        deepest known root containing it, else (None, absolute)."""
        path = os.path.abspath(path)
        best = None
        for r in self.list_roots():
            root = r['path'].rstrip(os.sep)
            if path == root or path.startswith(root + os.sep):
                if best is None or len(root) > len(best[1]):
                    best = (r['id'], root)
        if best is None:
            return None, path
        return best[0], os.path.relpath(path, best[1])

    # --------------------------------------------------------------- files --
    def add_file(self, path, role, subject=None, session_label=None, source='user',
                 operation_id=None, notes=''):
        """Index a file (or folder) for a subject. `subject`: code or id;
        None = inferred from the path. Re-adding an indexed path updates it."""
        path = os.path.abspath(path)
        if isinstance(subject, int):
            subject_id = subject
        else:
            subject_id = self.ensure_subject(subject or subject_from_path(path) or '')
        if session_label is None:
            session_label = session_from_path(path)
        size = mtime = None
        if os.path.isfile(path):
            st = os.stat(path)
            size, mtime = st.st_size, st.st_mtime
        root_id, stored = self._split(path)
        existing = self.conn.execute(
            'SELECT id FROM files WHERE path=? AND root_id IS ?', (stored, root_id)).fetchone()
        with self.conn:
            if existing:
                self.conn.execute(
                    'UPDATE files SET subject_id=coalesce(?, subject_id), role=?, session_label=?, '
                    'size=?, mtime=?, operation_id=coalesce(?, operation_id) WHERE id=?',
                    (subject_id, role, session_label, size, mtime, operation_id, existing['id']))
                return existing['id']
            cur = self.conn.execute(
                'INSERT INTO files (subject_id, session_label, role, root_id, path, size, mtime,'
                ' source, operation_id, notes, added_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                (subject_id, session_label, role, root_id, stored, size, mtime, source,
                 operation_id, notes, now()))
        return cur.lastrowid

    def resolve(self, file_row):
        """Absolute path of a files row (following its root)."""
        if file_row['root_id'] is None:
            return file_row['path']
        root = self.conn.execute('SELECT path FROM data_roots WHERE id=?',
                                 (file_row['root_id'],)).fetchone()
        return os.path.join(root['path'], file_row['path'])

    def list_files(self, subject_id=None, role=None):
        sql, args = 'SELECT * FROM files WHERE 1=1', []
        if subject_id is not None:
            sql += ' AND subject_id=?'; args.append(subject_id)
        if role:
            sql += ' AND role=?'; args.append(role)
        sql += ' ORDER BY session_label, role, path'
        return self.conn.execute(sql, args).fetchall()

    def remove_file(self, file_id):
        with self.conn:
            self.conn.execute('DELETE FROM files WHERE id=?', (file_id,))

    def move_file(self, file_id, new_path):
        """The user located a moved file: re-point the row at it."""
        new_path = os.path.abspath(new_path)
        root_id, stored = self._split(new_path)
        size = mtime = None
        if os.path.isfile(new_path):
            st = os.stat(new_path)
            size, mtime = st.st_size, st.st_mtime
        with self.conn:
            self.conn.execute('UPDATE files SET root_id=?, path=?, size=?, mtime=? WHERE id=?',
                              (root_id, stored, size, mtime, file_id))

    def locate_moved(self, file_id, search_dirs):
        """Look for a missing file by name (and size, when known) under
        search_dirs; re-point the row and return the new path, or None."""
        row = self.conn.execute('SELECT * FROM files WHERE id=?', (file_id,)).fetchone()
        name = os.path.basename(row['path'])
        for top in search_dirs:
            for dirpath, dirnames, filenames in os.walk(top):
                dirnames[:] = [d for d in dirnames if not d.startswith('.')]
                if name in filenames:
                    candidate = os.path.join(dirpath, name)
                    if row['size'] is None or os.path.getsize(candidate) == row['size']:
                        self.move_file(file_id, candidate)
                        return candidate
        return None

    def scan_root(self, root_path, root_name=None):
        """Index the sub-<id>/ses-<x>/... tree under root_path (also a single
        sub-<id> folder). Registers root_path as a data root. Returns
        {'subjects': n, 'files': n}."""
        root_path = os.path.abspath(root_path)
        if os.path.basename(root_path).startswith('sub-'):
            data_root, subject_dirs = os.path.dirname(root_path), [os.path.basename(root_path)]
        else:
            data_root = root_path
            subject_dirs = sorted(d for d in os.listdir(root_path)
                                  if d.startswith('sub-') and os.path.isdir(os.path.join(root_path, d)))
        self.add_root(root_name or os.path.basename(data_root.rstrip(os.sep)) or data_root, data_root)
        n_files = 0
        for sub in subject_dirs:
            subject_id = self.ensure_subject(sub)
            top = os.path.join(data_root, sub)
            for dirpath, dirnames, filenames in os.walk(top):
                dirnames[:] = [d for d in dirnames if not d.startswith('.')]
                rel_parts = os.path.relpath(dirpath, top).split(os.sep)
                for name in filenames:
                    role = _role_for(rel_parts, name)
                    if role is None:
                        continue
                    self.add_file(os.path.join(dirpath, name), role, subject_id, source='scan')
                    n_files += 1
        return {'subjects': len(subject_dirs), 'files': n_files}

    # ------------------------------------------------------- work sessions --
    @staticmethod
    def session_label(kind, entry):
        if kind == 'samri':
            return f"Animal {entry.get('animal_id', '?')}"
        path = entry.get('path', '')
        return f"{os.path.basename(os.path.dirname(path))}/{os.path.basename(path)}"

    def record_session(self, kind, entry, subject=None):
        """Record (or touch) the work session the app just opened. `entry` is
        MainWindow's restore recipe for it. Returns the session id."""
        entry = {k: v for k, v in entry.items() if k != 'timestamp'}
        key = str(entry.get('path') or entry.get('animal_id') or '')
        code = subject or entry.get('animal_id') or subject_from_path(entry.get('path'))
        subject_id = self.ensure_subject(code) if code else None
        t = now()
        with self.conn:
            self.conn.execute(
                'INSERT INTO work_sessions (subject_id, kind, dedup_key, entry_json, label,'
                ' created_at, last_opened_at) VALUES (?,?,?,?,?,?,?)'
                ' ON CONFLICT (kind, dedup_key) DO UPDATE SET'
                ' entry_json=excluded.entry_json, label=excluded.label,'
                ' last_opened_at=excluded.last_opened_at,'
                ' subject_id=coalesce(excluded.subject_id, work_sessions.subject_id)',
                (subject_id, kind, key, json.dumps(entry), self.session_label(kind, entry), t, t))
        row = self.conn.execute('SELECT id FROM work_sessions WHERE kind=? AND dedup_key=?',
                                (kind, key)).fetchone()
        if subject_id and kind != 'samri' and entry.get('path'):
            role = {'mri': 'mri', 'overlay': 'mri', 'trajectory': 'mri',
                    'ephys': 'ephys_recording', 'surgery': 'trajectory_plan'}.get(kind)
            if role and os.path.exists(entry['path']):
                self.add_file(entry['path'], role, subject_id, source='app')
        return row['id']

    def touch_session(self, kind, entry):
        key = str(entry.get('path') or entry.get('animal_id') or '')
        with self.conn:
            self.conn.execute('UPDATE work_sessions SET last_opened_at=? WHERE kind=? AND dedup_key=?',
                              (now(), kind, key))
        row = self.conn.execute('SELECT id FROM work_sessions WHERE kind=? AND dedup_key=?',
                                (kind, key)).fetchone()
        return row['id'] if row else None

    def list_sessions(self, subject_id=None, kinds=None):
        sql = ('SELECT w.*, s.code AS subject_code,'
               ' (SELECT count(*) FROM operations o WHERE o.session_id = w.id) AS n_operations,'
               ' (SELECT p.n_shanks FROM plan_states p WHERE p.session_id = w.id'
               '  ORDER BY p.updated_at DESC, p.id DESC LIMIT 1) AS plan_shanks'
               ' FROM work_sessions w LEFT JOIN subjects s ON s.id = w.subject_id WHERE 1=1')
        args = []
        if subject_id is not None:
            sql += ' AND w.subject_id=?'; args.append(subject_id)
        if kinds:
            sql += f" AND w.kind IN ({','.join('?' * len(kinds))})"; args += list(kinds)
        sql += ' ORDER BY w.last_opened_at DESC'
        return self.conn.execute(sql, args).fetchall()

    def delete_session(self, session_id):
        with self.conn:
            self.conn.execute('DELETE FROM work_sessions WHERE id=?', (session_id,))

    def import_session_history(self, state):
        """Fold last_session.json ({kind: [entry...]}) in, keeping its timestamps."""
        n = 0
        for kind, entries in (state or {}).items():
            for entry in entries:
                sid = self.record_session(kind, entry)
                ts = entry.get('timestamp')
                if ts:
                    with self.conn:
                        self.conn.execute(
                            'UPDATE work_sessions SET created_at=min(created_at, ?),'
                            ' last_opened_at=? WHERE id=?', (ts, ts, sid))
                n += 1
        return n

    def session_id_for(self, kind, entry_or_key):
        key = entry_or_key if isinstance(entry_or_key, str) else \
            str(entry_or_key.get('path') or entry_or_key.get('animal_id') or '')
        row = self.conn.execute('SELECT id FROM work_sessions WHERE kind=? AND dedup_key=?',
                                (kind, key)).fetchone()
        return row['id'] if row else None

    # ------------------------------------------------------- plan states --
    def save_plan_state(self, session_id, state, plan_id=None):
        """Write a trajectory plan (plan_state.snapshot). With `plan_id`, update
        that plan; otherwise start a new one. Returns the plan id. Older plans
        of the session beyond PLANS_KEPT_PER_SESSION are dropped."""
        t = now()
        args = (state.get('mri_file', ''), len(state.get('shanks', [])), json.dumps(state), t)
        with self.conn:
            if plan_id is not None and self.conn.execute(
                    'SELECT 1 FROM plan_states WHERE id=? AND session_id=?',
                    (plan_id, session_id)).fetchone():
                self.conn.execute('UPDATE plan_states SET mri_file=?, n_shanks=?, state_json=?,'
                                  ' updated_at=? WHERE id=?', args + (plan_id,))
            else:
                plan_id = self.conn.execute(
                    'INSERT INTO plan_states (mri_file, n_shanks, state_json, updated_at,'
                    ' created_at, session_id) VALUES (?,?,?,?,?,?)',
                    args + (t, session_id)).lastrowid
                self.conn.execute(
                    'DELETE FROM plan_states WHERE session_id=? AND id NOT IN (SELECT id FROM'
                    ' plan_states WHERE session_id=? ORDER BY updated_at DESC, id DESC LIMIT ?)',
                    (session_id, session_id, PLANS_KEPT_PER_SESSION))
        return plan_id

    def list_plan_states(self, session_id):
        return self.conn.execute('SELECT * FROM plan_states WHERE session_id=?'
                                 ' ORDER BY updated_at DESC, id DESC', (session_id,)).fetchall()

    def latest_plan_state(self, session_id):
        rows = self.list_plan_states(session_id)
        return rows[0] if rows else None

    # ---------------------------------------------------------- operations --
    def start_operation(self, name, subject=None, session_id=None, params=None):
        subject_id = subject if isinstance(subject, int) else (
            self.ensure_subject(subject) if subject else None)
        if subject_id is None and session_id is not None:
            row = self.conn.execute('SELECT subject_id FROM work_sessions WHERE id=?',
                                    (session_id,)).fetchone()
            subject_id = row['subject_id'] if row else None
        with self.conn:
            cur = self.conn.execute(
                'INSERT INTO operations (subject_id, session_id, name, status, params_json,'
                ' started_at) VALUES (?,?,?,?,?,?)',
                (subject_id, session_id, name, 'running',
                 json.dumps(params or {}, default=str), now()))
        return cur.lastrowid

    def finish_operation(self, op_id, status='done', message='', outputs=()):
        with self.conn:
            self.conn.execute('UPDATE operations SET status=?, message=?, finished_at=? WHERE id=?',
                              (status, message or '', now(), op_id))
        row = self.conn.execute('SELECT subject_id FROM operations WHERE id=?', (op_id,)).fetchone()
        for path, role in outputs:
            if path and os.path.exists(path):
                self.add_file(path, role, row['subject_id'] if row else None,
                              source='app', operation_id=op_id)

    def list_operations(self, subject_id=None, session_id=None, limit=500):
        sql = ('SELECT o.*, s.code AS subject_code FROM operations o'
               ' LEFT JOIN subjects s ON s.id = o.subject_id WHERE 1=1')
        args = []
        if subject_id is not None:
            sql += ' AND o.subject_id=?'; args.append(subject_id)
        if session_id is not None:
            sql += ' AND o.session_id=?'; args.append(session_id)
        sql += ' ORDER BY o.started_at DESC, o.id DESC LIMIT ?'
        args.append(limit)
        return self.conn.execute(sql, args).fetchall()


# operations still 'running' from before this process started were cut off
_process_start = now()
