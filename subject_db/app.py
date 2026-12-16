# This Python file uses the following encoding: utf-8
"""The app's side of the subject database: one shared ImplantDB, and safe
hooks for MainWindow and the workers. A database problem is logged and never
interrupts the user's work.

Database file: $IMPLANT_DB if set (tests), else paths_config's 'database'
key if set, else ~/.implant/implant.db. Keep it on a local disk: SQLite's
file locking is unreliable on network shares (SMB/NFS). The data itself can
live anywhere -- the database only stores paths.
"""
import logging
import os

from subject_db.db import ImplantDB, subject_from_path

_db = None
_failed = False


def db_path():
    env = os.environ.get('IMPLANT_DB')
    if env:
        return env
    try:
        import paths_config
        configured = paths_config._paths.get('database')
        if configured:
            return os.path.expanduser(configured)
    except Exception:
        pass
    return os.path.join(os.path.expanduser('~'), '.implant', 'implant.db')


def get_db():
    """The shared database, or None if it can't be opened (logged once)."""
    global _db, _failed
    if _db is not None:
        return _db
    if _failed:
        return None
    try:
        path = db_path()
        fresh = not os.path.exists(path)
        _db = ImplantDB(path)
        if fresh:
            _seed(_db)
    except Exception:
        logging.exception("Could not open the subject database")
        _failed = True
        _db = None
    return _db


def reset():
    """Forget the shared connection (tests; a changed database path)."""
    global _db, _failed
    if _db is not None:
        try:
            _db.close()
        except Exception:
            pass
    _db, _failed = None, False


def _seed(db):
    """A new database: register the configured data folders as roots and
    take over the recent-session history."""
    try:
        import paths_config
        for name, key in (('DATA', 'raw_base'), ('Raw scanner data', 'raw_base_samri')):
            folder = paths_config._paths.get(key)
            if folder and os.path.isdir(folder):
                db.add_root(name, folder)
    except Exception:
        logging.exception("Subject database: registering data roots failed")
    try:
        import json
        import main_window
        path = main_window._session_state_path
        if os.path.exists(path):
            with open(path) as f:
                db.import_session_history(json.load(f))
    except Exception:
        logging.exception("Subject database: importing last_session.json failed")


def _safe(fn):
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:
            logging.exception("Subject database: %s failed", fn.__name__)
            return None
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def current_subject(mw):
    """The subject the window is working on: the open work session's, else
    the Home page's Animal ID, else whatever the loaded file's path says."""
    db = get_db()
    sid = getattr(mw, '_db_session_id', None)
    if db is not None and sid is not None:
        row = db.conn.execute('SELECT s.code FROM work_sessions w JOIN subjects s '
                              'ON s.id = w.subject_id WHERE w.id=?', (sid,)).fetchone()
        if row:
            return row['code']
    samri = getattr(getattr(mw, 'Samri', None), 'animal_id', None)
    if samri:
        return samri
    animal = (getattr(mw, 'session', None) or {}).get('animal_id')
    if animal:
        return animal
    ephys = getattr(getattr(mw, 'Ephys', None), 'session_path', None)
    if isinstance(ephys, str):
        return subject_from_path(ephys)
    return None


@_safe
def record_session(mw, kind, entry):
    db = get_db()
    if db is None:
        return
    mw._db_session_id = db.record_session(kind, dict(entry))
    return mw._db_session_id


@_safe
def touch_session(mw, kind, entry):
    db = get_db()
    if db is None:
        return
    sid = db.touch_session(kind, entry)
    if sid is None:
        sid = db.record_session(kind, dict(entry))
    mw._db_session_id = sid
    return sid


@_safe
def add_file(mw, path, role, subject=None):
    """Index a file the app produced (skipped if it doesn't exist)."""
    db = get_db()
    if db is None or not path or not os.path.exists(path):
        return None
    return db.add_file(path, role, subject or current_subject(mw), source='app')


class _Op:
    """Handle for a running operation: done()/failed()/cancelled() once."""

    def __init__(self, op_id):
        self.op_id = op_id
        self._open = op_id is not None

    @_safe
    def done(self, message='', outputs=()):
        if self._open:
            self._open = False
            get_db().finish_operation(self.op_id, 'done', message, outputs)

    @_safe
    def failed(self, message=''):
        if self._open:
            self._open = False
            # the traceback's last line is the error; keep the whole thing short
            get_db().finish_operation(self.op_id, 'failed', (message or '')[-4000:])

    @_safe
    def cancelled(self, message=''):
        if self._open:
            self._open = False
            get_db().finish_operation(self.op_id, 'cancelled', message)


_SECRET_KEYS = ('password', 'passwd', 'token', 'secret', 'server', 'credential')


def _clean(params):
    """Parameters as stored: never credentials (the Bruker fetch input
    carries the server password), recursively."""
    if isinstance(params, dict):
        return {k: _clean(v) for k, v in params.items()
                if not any(s in str(k).lower() for s in _SECRET_KEYS)}
    if isinstance(params, (list, tuple)):
        return [_clean(v) for v in params]
    return params


@_safe
def _start(mw, name, params, subject):
    db = get_db()
    if db is None:
        return None
    return db.start_operation(name, subject or current_subject(mw),
                              getattr(mw, '_db_session_id', None), _clean(params))


def start_operation(mw, name, params=None, subject=None):
    """Record that `name` started; returns a handle to finish it."""
    return _Op(_start(mw, name, params, subject))


def track(mw, worker, name, params=None, subject=None, outputs=None):
    """Record a BusyWorker as operation `name`: finished by its own done/
    failed/cancelled signals. outputs: callable -> [(path, role)] of the
    files it produced, read when it's done. Call before worker.start()."""
    op = start_operation(mw, name, params, subject)
    if op.op_id is None:
        return op
    worker.done.connect(lambda: op.done(outputs=_outputs(outputs)))
    worker.failed.connect(lambda tb: op.failed(tb))
    worker.cancelled.connect(lambda: op.cancelled())
    return op


def _outputs(outputs):
    if outputs is None:
        return ()
    try:
        return list(outputs())
    except Exception:
        logging.exception("Subject database: collecting outputs failed")
        return ()
