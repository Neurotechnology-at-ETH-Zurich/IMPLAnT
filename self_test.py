# This Python file uses the following encoding: utf-8
"""`IMPLAnT --self-test`: does a packaged build have what it needs?

Imports the heavy libraries and IMPLAnT's own modules the way the app
does, runs the bundled ANTs tools and ffprobe once, and reports. Exits 0 if
everything required works. Run by packaging/build.py after every build and
by the CI workflow on each platform; also handy on a user's machine.
"""
import faulthandler
import importlib
import os
import subprocess
import sys
import traceback

REQUIRED_MODULES = [
    'numpy', 'scipy', 'SimpleITK', 'nibabel', 'pandas', 'pyqtgraph',
    'PySide6.QtWidgets', 'PySide6.QtSvg', 'PySide6.QtMultimedia',
    'vtkmodules.vtkRenderingCore', 'vtkmodules.vtkRenderingOpenGL2', 'pyvista', 'pyvistaqt',
    'nipype.interfaces.ants', 'qdarkstyle', 'pypdf', 'openpyxl', 'sqlite3',
    'ui_form', 'paths_config', 'subject_db.db', 'claude_link.tool_specs',
    'trajectory_planning.trajectory_planning_mri', 'trajectory_planning.plan_state',
    'trajectory_planning.channel_picker', 'core.electrode_localization', 'ephys.init_ephys',
    'samri.samri_main', 'electrode2geometry.python.geometry_core',
]
# loaded in their own worker processes; slow, so checked but only warned on
OPTIONAL_MODULES = ['tensorflow', 'tf_keras', 'xgboost']
ANTS_TOOLS = ['antsRegistration', 'antsApplyTransforms', 'N4BiasFieldCorrection']


def _check_import(name):
    try:
        importlib.import_module(name)
        return None
    except Exception:  # noqa: BLE001
        return traceback.format_exc(limit=2).strip().splitlines()[-1]


def _run(path, *args):
    """None if the program starts and answers (some ANTs tools exit 1 on
    --help/--version; a missing library or wrong architecture fails to
    start or prints nothing)."""
    try:
        r = subprocess.run([path, *args], capture_output=True, text=True, timeout=60)
    except Exception as exc:  # noqa: BLE001
        return str(exc)
    out = (r.stdout or '') + (r.stderr or '')
    if r.returncode in (0, 1) and out.strip() and 'Library not loaded' not in out \
            and 'error while loading shared libraries' not in out:
        return None
    return f"exit {r.returncode}: {out.strip()[:200]}"


_REPORT = None        # the report file, written line by line
HANG_SECONDS = 600    # dump every thread's stack to the report, then exit


def print(*parts):  # noqa: A001 -- also goes to the report file
    line = ' '.join(str(p) for p in parts)
    if _REPORT is not None:
        _REPORT.write(line + '\n')
        _REPORT.flush()
    if sys.stdout is not None:      # a windowed Windows build has no console
        sys.stdout.write(line + '\n')
        sys.stdout.flush()


def main(argv=None):
    """argv: [report_file] -- also write the report there (a windowed
    Windows build has no console to print to)."""
    global _REPORT
    argv = sys.argv[2:] if argv is None else argv
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    if argv:
        # line by line, so a run that hangs or crashes still shows how far
        # it got; the watchdog writes where it is stuck and exits
        _REPORT = open(argv[0], 'w', encoding='utf-8')
        faulthandler.enable(file=_REPORT)
        faulthandler.dump_traceback_later(HANG_SECONDS, exit=True, file=_REPORT)
    print(f"self-test: {sys.executable} ({sys.platform})")
    failures, warnings = [], []
    for name in REQUIRED_MODULES:
        print(f"     importing {name} ...")
        err = _check_import(name)
        print(f"{'ok  ' if err is None else 'FAIL'} import {name}" + (f"  ({err})" if err else ''))
        if err:
            failures.append(name)
    for name in OPTIONAL_MODULES:
        print(f"     importing {name} ...")
        err = _check_import(name)
        print(f"{'ok  ' if err is None else 'warn'} import {name}" + (f"  ({err})" if err else ''))
        if err:
            warnings.append(name)

    from paths_config import _paths, _data_dir, get_ffprobe_path
    if 'samri.samri_main' in failures:
        ants_bin = os.path.join(getattr(sys, '_MEIPASS', ''), _paths['ants_bin'])
    else:
        from samri.samri_main import _resolve_ants_bin
        ants_bin = _resolve_ants_bin(_paths['ants_bin'])
    print(f"     ANTs folder: {ants_bin}")
    suffix = '.exe' if os.name == 'nt' else ''
    for tool in ANTS_TOOLS:
        path = os.path.join(ants_bin, tool + suffix)
        print(f"     running {tool} ...")
        err = _run(path, '--help') if os.path.isfile(path) else f"missing: {path}"
        print(f"{'ok  ' if err is None else 'FAIL'} {tool}" + (f"  ({err})" if err else ''))
        if err:
            failures.append(tool)
    ffprobe = get_ffprobe_path()
    err = _run(ffprobe, '-version')
    print(f"{'ok  ' if err is None else 'warn'} ffprobe ({ffprobe})" + (f"  ({err})" if err else ''))
    if err:
        warnings.append('ffprobe')

    print(f"data folder: {_data_dir}")
    print(f"self-test: {len(failures)} failed, {len(warnings)} warnings")
    if _REPORT is not None:
        faulthandler.cancel_dump_traceback_later()
        _REPORT.close()
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
