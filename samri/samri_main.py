# import samri
import nipype.interfaces.ants.registration as _nr_reg
_orig_format = _nr_reg.Registration._format_registration

def _patched_format_registration(self):
    cmd = _orig_format(self)
    cmd = cmd.replace(", NULL ]", " ]")
    import re
    cmd = re.sub(r"--masks \[ NULL \]\s*", "", cmd)
    cmd = re.sub(r"--masks \[ (\S+) \]", r"--masks \1", cmd)
    return cmd

_nr_reg.Registration._format_registration = _patched_format_registration

from samri.samri.pipelines.reposit import bru2bids
from samri.samri.pipelines.preprocess import structural,biascorrect_only
import os
import shutil
import signal
import subprocess
import threading
import samri.data_fetcher as data_fetcher
import sys
import glob
import json
import tempfile
import numpy as np
from PySide6 import QtWidgets
import pandas as pd
import SimpleITK as sitk
import nibabel as nib
from PySide6.QtWidgets import QMessageBox
from file_handling.resample_data import ResampleData
from file_handling.mri_volume import MRIVolume


class _ShimLoadMRI:
    """Minimal stand-in for a LoadMRI instance -- just enough for
    ResampleData.resampling25um to run outside the GUI (this pipeline class
    has no loaded MRI volume/session of its own)."""
    def __init__(self, volumes, session_path):
        self.volumes = volumes
        self.session_path = session_path

def _index_to_physical_affine(img):
    """(origin, A) such that physical_point = origin + A @ index, matching
    sitk.Image's TransformIndexToPhysicalPoint convention (xyz index, xyz
    physical mm)."""
    origin = np.array(img.GetOrigin(), dtype=np.float64)
    spacing = np.array(img.GetSpacing(), dtype=np.float64)
    direction = np.array(img.GetDirection(), dtype=np.float64).reshape(3, 3)
    return origin, direction * spacing[np.newaxis, :]


def _build_fixed_moving_correspondence(fixedImg, movingImg, transform_moving2fixed,
                                        fixed_out_path, moving_out_path, chunk_size=32):
    """Vectorized replacement for what used to be a pure-Python triple
    for-loop over every voxel index of fixedImg (the atlas volume -- 512x
    1024x512 = ~268M voxels for the WHS SD rat atlas), calling
    TransformIndexToPhysicalPoint/TransformPoint/TransformPhysicalPointToIndex
    one voxel at a time. That per-voxel Python/SimpleITK call overhead, not
    the actual math, is what made the step take on the order of 10 hours.

    transform_moving2fixed.TransformPoint is only evaluated once per voxel
    here too, just in bulk via TransformToDisplacementField (a single
    compiled ITK pass over a chunk of the fixedImg grid, which is how
    ITK/ANTs apply such transforms already) instead of one Python call per
    voxel. The index<->physical conversions (pure affine, no transform
    involved) are vectorized with numpy, matching ITK's own formula and its
    round-half-up convention (TransformPhysicalPointToIndex rounds via
    itk::Math::RoundHalfIntegerUp, i.e. floor(x + 0.5), not numpy's
    round-half-to-even) so the rounded integer indices match exactly.

    Writes fixed/moving indices straight to fixed_out_path/moving_out_path
    as memory-mapped .npy files, chunk_size x-slices at a time, instead of
    building the full (N,3) arrays in RAM first -- for the WHS SD rat atlas
    that's ~6.4GB per array, and holding several such arrays live at once
    is exactly what got this OOM-killed on a machine that's already running
    with most of its swap in use. The two files end up byte-for-byte the
    same as np.save(path, np.array(...)) would have produced (same dtype,
    shape, C order), just written incrementally."""
    size = fixedImg.GetSize()
    n = size[0] * size[1] * size[2]

    fixed_mm = np.lib.format.open_memmap(fixed_out_path, mode='w+', dtype=np.int64, shape=(n, 3))
    moving_mm = np.lib.format.open_memmap(moving_out_path, mode='w+', dtype=np.int64, shape=(n, 3))

    fixed_origin, fixed_A = _index_to_physical_affine(fixedImg)
    moving_origin, moving_A = _index_to_physical_affine(movingImg)
    moving_A_inv = np.linalg.inv(moving_A)

    pos = 0
    for x_start in range(0, size[0], chunk_size):
        cx = min(chunk_size, size[0] - x_start)

        xs, ys, zs = np.meshgrid(np.arange(x_start, x_start + cx), np.arange(size[1]), np.arange(size[2]),
                                  indexing='ij')
        idx_chunk = np.stack([xs.ravel(), ys.ravel(), zs.ravel()], axis=1).astype(np.int64)
        n_chunk = idx_chunk.shape[0]

        # same grid as fixedImg, just offset to start at x_start (so index (i,j,k)
        # within the chunk maps to full-grid index (x_start+i, j, k))
        chunk_origin = fixedImg.TransformIndexToPhysicalPoint([x_start, 0, 0])
        disp_field = sitk.TransformToDisplacementField(
            transform_moving2fixed,
            sitk.sitkVectorFloat64,
            [cx, size[1], size[2]],
            chunk_origin,
            fixedImg.GetSpacing(),
            fixedImg.GetDirection(),
        )
        # GetArrayFromImage is zyx (numpy convention); transpose to xyz (x slowest,
        # z fastest) so raveling matches idx_chunk's x-outer/y-middle/z-inner order
        disp_xyz = np.transpose(sitk.GetArrayFromImage(disp_field), (2, 1, 0, 3)).reshape(-1, 3)

        fixed_phys_chunk = idx_chunk.astype(np.float64) @ fixed_A.T + fixed_origin
        moving_phys_chunk = fixed_phys_chunk + disp_xyz
        moving_cont_idx = (moving_phys_chunk - moving_origin) @ moving_A_inv.T

        fixed_mm[pos:pos + n_chunk] = idx_chunk
        moving_mm[pos:pos + n_chunk] = np.floor(moving_cont_idx + 0.5).astype(np.int64)
        pos += n_chunk

    fixed_mm.flush()
    moving_mm.flush()


def _warn_incomplete_scans(raw_base):
    count = 0
    for session in os.listdir(raw_base):
        session_path = os.path.join(raw_base, session)
        if not os.path.isdir(session_path):
            continue
        for scan in sorted(os.listdir(session_path)):
            if not scan.isdigit():
                continue
            twodseq = os.path.join(session_path, scan, 'pdata', '1', '2dseq')
            if not os.path.exists(twodseq):
                protocol = '(empty)'
                acqp = os.path.join(session_path, scan, 'acqp')
                if os.path.exists(acqp):
                    lines = open(acqp).readlines()
                    for i, line in enumerate(lines):
                        if line.startswith('##$ACQ_protocol_name=') and i + 1 < len(lines):
                            protocol = lines[i + 1].strip().strip('<>') or '(empty)'
                            break
                print(f"[SAMRI] No 2dseq in session {session}, scan {scan}"
                      f" (protocol: {protocol}) — scan will be skipped")
                count += 1
    return count


from paths_config import _base_dir, _exe_dir, _paths, save_paths
from mrid_utils.atlas_registry import ATLASES, DEFAULT_ATLAS, get_atlas_file_path, record_registration_atlas
from mrid_utils import atlas_switch
from samri import registration_params


def _atlas_entry_for(samri_input):
    """SAMRI registration runs against whichever atlas/species was
    explicitly chosen in comboBox_samriSpecies (SAMRI_InputDock.get_values,
    threaded through samri_input['atlas_id']) -- never whatever atlas
    happens to be _paths['active_atlas'], which is a same-session,
    visualization-only override for the live in-view atlas switchers in
    trajectory planning / the ephys 3D view (see mrid_utils/atlas_switch.py)
    and must never silently steer an actual registration run onto e.g. the
    microscopic whs_sd_swc_female_rat atlas, whose annotation/reference
    files aren't meant to be used as a registration target. Falls back to
    DEFAULT_ATLAS (WHS) for callers/older saved sessions with no atlas_id
    key at all. Returns the full registry entry (not just ['files']) since
    resolving an actual path also needs entry['subfolder'] -- see
    get_atlas_file_path."""
    return ATLASES[samri_input.get('atlas_id', DEFAULT_ATLAS)]


def _registration_template_and_mask(atlas_entry, atlas_folder):
    """(template_path, mask_path) to actually register against -- atlases
    with a separate, coarser registration_template/registration_mask pair
    (e.g. mouse_dsurqe's 200um pair vs. its 40um atlas_template/atlas_mask,
    see mrid_utils/atlas_registry.py) use that; every other atlas (no such
    split) falls back to its plain atlas_template/atlas_mask, same as
    before. Uses get_atlas_file_path (not a bare os.path.join(atlas_folder,
    filename)) so this also works for an atlas whose files live under a
    subfolder of atlas_folder."""
    files = atlas_entry['files']
    template_key = 'registration_template' if 'registration_template' in files else 'atlas_template'
    mask_key = 'registration_mask' if 'registration_mask' in files else 'atlas_mask'
    template = get_atlas_file_path(atlas_folder, atlas_entry, template_key)
    mask = get_atlas_file_path(atlas_folder, atlas_entry, mask_key)
    return template, mask

def _resolve_ants_bin(raw):
    if os.path.isabs(raw):
        return raw
    if getattr(sys, 'frozen', False):
        # MRID_GUI.spec bundles ants/bin via PyInstaller's own `binaries` --
        # in a onedir build that lands under _internal/ (PyInstaller's
        # default --contents-directory), which is exactly what _MEIPASS
        # points at, not the top-level dir next to the executable. Check
        # that first; keep the old exe-relative candidates as a fallback
        # (e.g. a build made with --contents-directory . to disable the
        # _internal split).
        exe_dir = os.path.dirname(sys.executable)
        candidates = [os.path.join(_base_dir, raw),
                      os.path.join(exe_dir, raw), os.path.join(os.path.dirname(exe_dir), raw)]
    else:
        candidates = [os.path.join(_base_dir, raw)]
    return next((c for c in candidates if os.path.isdir(c)), candidates[0])

def _setup_ants_env():
    """Puts SAMRI's bundled ANTs binaries on PATH/ANTSPATH -- must run in
    whichever process actually calls bru2bids/structural/biascorrect_only
    (they shell out to antsRegistration etc.), so samri_worker.py calls this
    itself instead of relying on the GUI process having done it."""
    _ANTS_BIN = _resolve_ants_bin(_paths['ants_bin'])
    if os.path.isdir(_ANTS_BIN) and _ANTS_BIN not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = _ANTS_BIN + os.pathsep + os.environ.get("PATH", "")
    os.environ["ANTSPATH"] = _ANTS_BIN


def _do_bruker2bids(samri_input):
    """Pure logic behind InitSAMRI's old start_bruker2_bids -- runs inside
    samri_worker.py's subprocess, not here; takes/returns plain data only."""
    server = samri_input['server']
    password = samri_input['password']
    animal_id = samri_input['animal_id']

    # Enables bru2bids
    bids_flag = samri_input['bids_flag'] #True

    # Raw data to bids conversion
    data_base = _paths['raw_base']   # DATA/ root, used for the final copy
    raw_base_samri = samri_input['raw_base_samri']
    raw_base = samri_input['raw_base_samri'] + animal_id
    samri_reg_dir = os.path.join(samri_input['raw_base_samri'], animal_id)
    if not samri_input['fetch']:
        bids_base = samri_reg_dir
        return {'animal_id': animal_id, 'data_base': data_base,
                'raw_base_samri': raw_base_samri, 'bids_base': bids_base}

    raw_base_existed = os.path.exists(raw_base)
    samri_reg_dir_existed = os.path.exists(samri_reg_dir)
    if not raw_base_existed:
        os.makedirs(raw_base)
    os.makedirs(samri_reg_dir, exist_ok=True)

    bids_base = samri_reg_dir
    ds_store = os.path.join(raw_base, '.DS_Store')
    if os.path.exists(ds_store):
        os.remove(ds_store)
    #call(['chmod', '-R', 'u+rwX', raw_base]) # every new file is writeable

    try:
        #A = get_data_selection(raw_base)
        data_fetcher.main(server=server, password=password, local_path=raw_base, animal_id=animal_id,local_fodler=samri_input['raw_base_samri'])
    except Exception:
        # don't leave empty folders behind for an animal ID/session that
        # never actually fetched anything (e.g. server unreachable) --
        # only remove them if fetching didn't get far enough to write
        # anything into them, and they didn't already exist beforehand
        if not raw_base_existed and os.path.exists(raw_base) and not os.listdir(raw_base):
            os.rmdir(raw_base)
        if not samri_reg_dir_existed and os.path.exists(samri_reg_dir) and not os.listdir(samri_reg_dir):
            os.rmdir(samri_reg_dir)
        raise

    if bids_flag:
        # for file in bids_base:
        exclude_sessions = [""]
    if samri_input['exclude_existing'] and os.path.exists(bids_base):
        if os.path.exists(bids_base+"/bids/sub-"+animal_id):
            #if os.path.exists(bids_base+"/bids/sub-"+animal_id):
            for file in os.listdir(bids_base+"/bids/sub-"+animal_id):
                filename = os.fsdecode(file)
                if filename.startswith("ses-"):
                    exclude_sessions.append(filename.split("ses-")[-1])

    _warn_incomplete_scans(raw_base)

    bids_work_dir = os.path.join(bids_base, 'bids_work')
    if os.path.exists(bids_work_dir):
        print(f'[SAMRI] Clearing nipype cache at {bids_work_dir}')
        shutil.rmtree(bids_work_dir)

    bru2bids(raw_base,
            #functional_match={"acquisition": ["geEPI"]},
            # structural_match={"acquisition": ["T2starMapMGE"]},
            structural_match={"acquisition": ["TurboRARE", "UTE","TOF", "T1Flash", "T2TurboRARE", "T2TurboRAREhighRes", "T2MapMSME", "RAREInvRec", "TurboRARE3D", "T2starMapMGE"]},
            out_base=bids_base,
            exclude={"session": exclude_sessions},
            keep_work=True,
            )

    # Run Diagnostics
    ##diagnose(bids_base+"/bids/sub-"+animal_id) - not working: wrong mach_regex?

    return {'animal_id': animal_id, 'data_base': data_base,
            'raw_base_samri': raw_base_samri, 'bids_base': bids_base}


def _do_biascorrection(bids_base, animal_id, samri_input):
    """Pure logic behind InitSAMRI's old biascorrection -- runs inside
    samri_worker.py's subprocess, not here."""
    # Enables registering
    #base_path= samri_input['base_path'] #"/Users/mri_registration/SAMRI/samri_output/"
    #working_session = samri_input['working_session']
    #register = samri_input['register'] #False

    # Registers post-op images to pre-op images
    #presurgery = samri_input['presurgery'] #False
    # Enables elastic registering
    #elastic = samri_input['elastic'] #True
    register_key = samri_input['register_key'] #["TurboRARE"]
    #num_threads = samri_input['num_threads'] #8
    tasks = samri_input['tasks'] #["coronal"]

    # Sessions to be excluded
    sessions = [""]
    for file in os.listdir(bids_base+"/bids/sub-"+animal_id):
        filename = os.fsdecode(file)
        if filename.startswith("ses-"):
            if filename.split("ses-")[-1] != samri_input['working_session'][0]:
                sessions.append(filename.split("ses-")[-1])

    atlas_entry = _atlas_entry_for(samri_input)
    atlas, full_atlas_mask = _registration_template_and_mask(atlas_entry, samri_input['atlas_folder'])
    atlas_mask = full_atlas_mask if samri_input['atlas_mask'] else []

    filepath = biascorrect_only(bids_base=bids_base+'/bids',
        template=atlas,
        debug=True,
        exclude={"session": sessions},
        functional_match={},
        keep_work=True,
        n_jobs=False,
        n_jobs_percentage=0.8,
        out_base=bids_base+'/results',
        registration_mask=atlas_mask,
        sessions=[],
        structural_match={"acq": register_key, "task": tasks, "type": ["anat"]},
        subjects=[],
        workflow_name='generic',
        #enforce_dummy_scans=DUMMY_SCANS,
    )

    return filepath


def _do_registration(bids_base, animal_id, samri_input):
    """Pure logic behind InitSAMRI's old start_registration -- runs inside
    samri_worker.py's subprocess, not here."""

    # Enables registering
    register = samri_input['register'] #False

    # Registers post-op images to pre-op images
    presurgery = samri_input['presurgery'] #False
    # Enables elastic registering
    elastic = samri_input['elastic'] #True
    register_key = samri_input['register_key'] #["TurboRARE"]
    num_threads = samri_input['num_threads'] #8
    tasks = samri_input['tasks'] #["coronal"]

    # Sessions to be excluded
    sessions = [""]
    for file in os.listdir(bids_base+"/bids/sub-"+animal_id):
        filename = os.fsdecode(file)
        if filename.startswith("ses-"):
            if filename.split("ses-")[-1] != samri_input['working_session'][0]:
                sessions.append(filename.split("ses-")[-1])

    # Moving image mask
    moving_img_mask_path = []
    if samri_input['moving_mask']:
        moving_img_mask_path = samri_input['moving_img_mask_name']

    atlas_entry = _atlas_entry_for(samri_input)
    atlas, full_atlas_mask = _registration_template_and_mask(atlas_entry, samri_input['atlas_folder'])
    atlas_mask = full_atlas_mask if samri_input['atlas_mask'] else []

    if register:
        filepath = structural(
            bids_base=bids_base+'/bids',
            template=atlas,
            out_base=bids_base+'/results',
            presurgery=presurgery,
            structural_match={"acq": register_key, "task": tasks, "type": ["anat"]},
            debug=True,
            keep_work=True,
            elastic=elastic,
            moving_img_mask=moving_img_mask_path,
            registration_mask=atlas_mask,
            num_threads=num_threads,
            reference_template=atlas,
            # presurgery_template=presurgery_atlas,
            exclude={"session": sessions},
            # custom stages from "Registration Parameters..." -- absent
            # (None) means SAMRI's own Elastic/Presurgery-based defaults
            registration_stages=samri_input.get('registration_stages'),
            registration_globals=samri_input.get('registration_globals'),
            )


        #copy h5 file to registration folder
        # Deliberately the fine-resolution atlas_volume (labels grid), NOT
        # the (possibly coarser) registration_template used just above for
        # the actual ANTs registration -- see mrid_utils/atlas_registry.py's
        # mouse_dsurqe entry: its 40um and 200um files were confirmed to
        # share an identical physical origin/orientation, so applying the
        # transform (fit at 200um) onto this finer 40um grid is exactly what
        # produces geometrically correct, higher-precision channel-to-region
        # mapping downstream.
        fixedImg = sitk.ReadImage(get_atlas_file_path(samri_input['atlas_folder'], atlas_entry, 'atlas_volume'))
        # actually call ResampleData.resampling25um (file_handling/resample_data.py)
        # instead of reimplementing it -- it only needs a LoadMRI-shaped
        # object exposing .volumes[index].file_path/.raw_DICOMOrient and
        # .session_path, which this pipeline class doesn't otherwise have.
        raw_DICOMOrient = "".join(nib.aff2axcodes(nib.load(filepath).affine))
        _volume = MRIVolume(file_path=filepath, slices={}, DICOMOrient=raw_DICOMOrient,
                             raw_DICOMOrient=raw_DICOMOrient, view_names=[])
        _shim_loadmri = _ShimLoadMRI(volumes={0: _volume}, session_path=os.path.dirname(filepath))
        resampled25um_path = ResampleData(_shim_loadmri).resampling25um(0)
        # plain read, no extra reorientation: TransformPhysicalPointToIndex/
        # TransformIndexToPhysicalPoint already handle any orientation
        # difference against whatever grid this correspondence later gets
        # reprojected onto (mri_label_overlay.py's reconcile_raw_to_display_
        # indices) via physical-space math -- forcing this to "RAS" here
        # would only need to be undone consistently everywhere else that
        # reads this same correspondence, for no actual benefit.
        movingImg = sitk.ReadImage(resampled25um_path)
        csv_path = f"{bids_base}/results/generic_work/data_selection.csv"
        df = pd.read_csv(csv_path, index_col=0)
        #original_path = f"{'_'.join(filepath.split('_')[:-1])}.nii.gz"
        #print(df['path'],flush=True)
        #print('op',filepath,original_path,flush=True)
        idx = df.loc[df['path'] == filepath].index[0] #original_path?
        transformPath = f"{bids_base}/results/generic_work/_ind_type_{idx}/s_register/output_Composite.h5"
        transform_moving2fixed = sitk.ReadTransform(transformPath)

        #save files
        folder = f"{bids_base}/bids/sub-{animal_id}/ses-{samri_input['working_session'][0]}/registration"
        os.makedirs(folder, exist_ok=True)
        _build_fixed_moving_correspondence(
            fixedImg, movingImg, transform_moving2fixed,
            f"{folder}/fixed_img-indeces.npy",
            f"{folder}/moving_img_resampled25um-indeces.npy",
        )
        shutil.copy(transformPath, f"{folder}/output_Composite.h5")
        # Records which atlas this correspondence/transform was actually
        # built against, so every later consumer (trajectory planning,
        # electrode localization) can detect a mismatched atlas/species
        # selection loudly and specifically -- see check_registration_atlas.
        record_registration_atlas(folder, samri_input.get('atlas_id', DEFAULT_ATLAS))


    return filepath


class SamriCancelToken:
    """Bridges BusyOverlay's Cancel button (GUI thread) to the live SAMRI
    worker subprocess spawned by _run_worker_subprocess, well after this
    token is constructed, on a BusyWorker QThread. Plain stdlib
    synchronization only (no Qt) -- .cancel() must be safely callable from
    the GUI thread regardless of whether the subprocess has been created
    yet."""
    def __init__(self):
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._proc = None

    def bind_process(self, proc):
        with self._lock:
            self._proc = proc
            already_cancelled = self._event.is_set()
        if already_cancelled:
            self._terminate()

    def cancel(self):
        self._event.set()
        self._terminate()

    def is_cancelled(self):
        return self._event.is_set()

    def _terminate(self):
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        try:
            if os.name == 'posix':
                os.killpg(proc.pid, signal.SIGTERM)
            else:
                proc.terminate()
        except ProcessLookupError:
            return
        t = threading.Timer(5.0, self._force_kill)
        t.daemon = True
        t.start()

    def _force_kill(self):
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        try:
            if os.name == 'posix':
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except ProcessLookupError:
            pass


def _run_worker_subprocess(op, payload, on_progress=None, cancel_token=None):
    """Runs one SAMRI pipeline stage (op: 'init'|'register'|'biascorrect') in
    a separate OS process (samri/samri_worker.py) instead of in this one --
    mirrors ephys/init_ephys.py's _run_ripple_detection/--ripple-worker
    precedent. Always called from InitSAMRI's methods, which only ever run
    inside a BusyWorker QThread (never the GUI thread), so blocking here on
    the child via readline is fine.

    Unlike --ripple-worker (which buffers via subprocess.run(capture_output=
    True) since ripple detection is quick), this streams the child's stdout
    line by line into print() as it arrives -- a SAMRI registration can run
    for hours, and sys.stdout is process-global, so if LogAdapter has
    already redirected it (see gui_utils/busy_worker.py callers), this still
    shows up live in plainTextEdit_SAMRI exactly like an in-process
    print()/logging call would, just relayed from the child. on_progress,
    if given, is called with the same stripped line -- BusyOverlay.set_message
    wired through BusyWorker.progress by callers that want live overlay text
    (see main_window.py's start_registration).

    On a non-zero exit, raises RuntimeError with the last ~4000 characters
    of combined stdout/stderr, following the same tail-slicing convention as
    _run_ripple_detection's `proc.stderr[-1000:]`. If the child was killed by
    a signal (returncode < 0, e.g. OOM-killed), the message explicitly says
    "killed" -- main_window.py's on_registration_failed keyword-matches the
    formatted traceback for 'killed' (among other OOM keywords) to offer a
    "retry with fewer threads" dialog, and that must keep matching.

    If cancel_token is given and .cancel() was called (regardless of the
    resulting returncode -- we just killed it, so a nonzero exit is expected,
    not a real failure), raises WorkerCancelled instead, which BusyWorker
    routes to its `cancelled` signal rather than `failed`."""
    frozen = getattr(sys, 'frozen', False)
    worker_dir = getattr(sys, '_MEIPASS', _base_dir)
    script = os.path.join(worker_dir, 'samri', 'samri_worker.py')
    cmd = [sys.executable, '--samri-worker'] if frozen else [sys.executable, script]

    with tempfile.TemporaryDirectory() as tmp:
        input_path = os.path.join(tmp, 'input.json')
        output_path = os.path.join(tmp, 'output.json')
        with open(input_path, 'w') as f:
            json.dump(payload, f)

        cmd = cmd + ['--op', op, '--input', input_path, '--output', output_path]
        # start_new_session so a cancel can kill this whole process's group,
        # not just it -- nipype's MultiProc plugin spawns its own child pool
        # under this subprocess, which a plain terminate() would orphan.
        # POSIX only; best-effort (no process-group kill) on Windows.
        popen_kwargs = {'start_new_session': True} if os.name == 'posix' else {}
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, bufsize=1, **popen_kwargs)
        if cancel_token is not None:
            cancel_token.bind_process(proc)

        tail = ''
        for line in proc.stdout:
            print(line, end='', flush=True)
            tail = (tail + line)[-4000:]
            if on_progress is not None and line.strip():
                on_progress(line.strip())
        proc.wait()

        if cancel_token is not None and cancel_token.is_cancelled():
            from gui_utils.busy_worker import WorkerCancelled
            raise WorkerCancelled()

        if proc.returncode != 0:
            outcome = 'was killed' if proc.returncode < 0 else f'failed (exit code {proc.returncode})'
            raise RuntimeError(f"SAMRI {op} subprocess {outcome}.\n{tail}")

        with open(output_path) as f:
            return json.load(f)


class InitSAMRI:
    def __init__(self,samri_input):
        result = _run_worker_subprocess('init', samri_input)
        self.animal_id = result['animal_id']
        self.data_base = result['data_base']
        self.raw_base_samri = result['raw_base_samri']
        self.bids_base = result['bids_base']

    def biascorrection(self,samri_input):
        payload = dict(samri_input, _bids_base=self.bids_base, _animal_id=self.animal_id)
        result = _run_worker_subprocess('biascorrect', payload)
        return result.get('filepath')

    def start_registration(self,samri_input,on_progress=None,cancel_token=None):
        # Stashed for visualize_results below (called later, after this
        # returns, with no samri_input of its own) so it shows the same
        # atlas/species this subject was actually just registered against.
        self.atlas_id = samri_input.get('atlas_id', DEFAULT_ATLAS)
        payload = dict(samri_input, _bids_base=self.bids_base, _animal_id=self.animal_id)
        result = _run_worker_subprocess('register', payload, on_progress=on_progress,
                                         cancel_token=cancel_token)
        return result.get('filepath')


    def visualize_results(self,MW,logging):

        MW.ui.stackedWidget_3d.setVisible(False)

        atlas_id = getattr(self, 'atlas_id', DEFAULT_ATLAS)
        path_main = get_atlas_file_path(_paths['atlas_folder'], ATLASES[atlas_id], 'atlas_volume')
        MW.restart_gui(path_main, full_restart=False,label_file=True,data_view='coronal')
        MW.ui.dockWidget_ephys.setVisible(False)
        MW.ui.textEdit_SAMRI_reg.setVisible(True)
        MW.ui.tabWidget.setCurrentIndex(0)
        box = MW.ui.page_3D
        layout = box.layout()
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setColumnStretch(2, 1)
        layout.setColumnStretch(3, 0)

        #add image
        csv_path = f"{self.bids_base}/results/generic_work/data_selection.csv"
        df = pd.read_csv(csv_path, index_col=0)
        idx = df.loc[df['path'] == self.output_filepath].index[0]
        img_path = f"{self.bids_base}/results/generic_work/_ind_type_{idx}/s_warp/{os.path.basename(self.output_filepath)}"


        MW.FileLoader.layer_index += 1
        MW.FileLoader.initialize_file(img_path,MW.FileLoader.layer_index,'coronal',0)
        current_text = MW.ui.file_name_displayed.text()
        MW.ui.file_name_displayed.setText(current_text + "\nFile loaded: " + os.path.basename(img_path))
        MW.ui.comboBox_movingimg.addItem(os.path.basename(img_path))
        MW.LoadMRI.movingimg_filename.append(img_path)
        MW.LoadMRI.combo_Regimgname = MW.ui.comboBox_movingimg

        logging.info("SAMRI finished")



class SAMRI_InputDialog:
    def __init__(self, MW,parent=None):
        self.MW = MW
        self.raw_base = self.MW.ui.lineEdit_rawBase
        self.raw_base.setText(_paths['raw_base_samri'])
        self.raw_base.textChanged.connect(self.check_rawbase)
        self.MW.ui.pushButton_browse.clicked.connect(self.browse_path)

        bruker_info_path = os.path.join(_base_dir, 'samri', 'bruker_info.json')
        bruker_info = {}
        if os.path.exists(bruker_info_path):
            with open(bruker_info_path) as f:
                bruker_info = json.load(f)
        self.server       = self.MW.ui.lineEdit_server
        self.server.setText(bruker_info.get("server", ""))
        self.password     = self.MW.ui.lineEdit_password
        self.password.setText(bruker_info.get("password", ""))
        self.password.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)

        self.bids_flag = self.MW.ui.checkBox_bidsflag
        self.bids_flag.setChecked(True)

        self.animal_id = self.MW.ui.lineEdit_animalid
        self.animal_id.textChanged.connect(self.check_rawbase)

        self.MW.ui.pushButton_fetch.clicked.connect(lambda: self.get_values(fetch=True))
        self.MW.ui.pushButton_continue.clicked.connect(lambda: self.get_values(fetch=False))
        self.MW.ui.pushButton_re_fetch.clicked.connect(lambda: self.get_values(fetch=True,exclude_existing=False))
        self.MW.ui.pushButton_credentials.clicked.connect(self.save_bruker_info)


    def browse_path(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self.MW, "Select Folder", self.raw_base.text())
        if path:
            self.raw_base.setText(path)

    def check_rawbase(self):
        if os.path.exists(self.raw_base.text() + self.animal_id.text()):
            self.MW.ui.pushButton_continue.setEnabled(True)
            self.MW.ui.pushButton_re_fetch.setEnabled(True)
        else:
            self.MW.ui.pushButton_continue.setEnabled(False)
            self.MW.ui.pushButton_re_fetch.setEnabled(False)

    def save_raw_base(self):
        """Persist the current raw-data path into paths_config.json, so it's
        remembered as the default next time -- not written automatically
        (raw_base_samri already survives the current session via
        last_session.json, see main_window.py, but that's a narrower per-
        session cache, not the actual config file). Wire a "Save" button's
        clicked signal to this once one exists in form.ui."""
        save_paths(raw_base_samri=self.raw_base.text())

    def save_bruker_info(self):
        """Persist the current Bruker server/password into samri/bruker_
        info.json. Deliberately separate from save_raw_base/paths_config.
        json -- this is a real credential, not a path, so it only ever
        gets written here, on an explicit save action, never bundled by
        MRID_GUI.spec (see its samri/ exclusion) and never folded into the
        generic paths_config.json save. Wire a "Save" button's clicked
        signal to this once one exists in form.ui."""
        bruker_info_path = os.path.join(_base_dir, 'samri', 'bruker_info.json')
        with open(bruker_info_path, 'w') as f:
            json.dump({"server": self.server.text(), "password": self.password.text()}, f, indent=4)

    def get_values(self,fetch=True,exclude_existing=True):
        """Call after exec() to retrieve all values."""
        samri_input = {
            "server":               self.server.text(),
            "password":             self.password.text(),
            "animal_id":            self.animal_id.text(),
            "bids_flag":            self.bids_flag.isChecked(),
            "raw_base_samri":       self.raw_base.text(),
            "fetch":                fetch,
            "exclude_existing":     exclude_existing,
        }
        self.MW.fetch_data(samri_input)

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    dlg = SAMRI_InputDialog()


class SAMRI_InputDock:
    def __init__(self, MW,parent=None):
        self.MW = MW
        self.ui = MW.ui

        self.connect_buttons()


    def connect_buttons(self):
        self.ui.lineEdit_animalID.setText(f"Animal ID: {self.MW.Samri.animal_id}")
        self.ui.lineEdit_bru2_path.setText(_paths['raw_base_samri'])
        self.ui.lineEdit_base_path.setText(_paths['raw_base_samri'])
        self.ui.lineEdit_atlas_path.setText(_paths['atlas_folder'])

        self.ui.pushButton_browseBru2.clicked.connect(lambda: self.browse_path(self.ui.lineEdit_bru2_path))
        self.ui.pushButton_browseBase.clicked.connect(lambda: self.browse_path(self.ui.lineEdit_base_path))
        self.ui.pushButton_browseAtlas.clicked.connect(lambda: self.browse_path(self.ui.lineEdit_atlas_path))
        self.ui.pushButton_browseMov.clicked.connect(lambda: self.browse_path(self.ui.lineEdit_movMask,file=True))
        self.ui.pushButton_paths.clicked.connect(self.save_all_paths)

        # fill comboboxes
        print(self.MW.Samri.bids_base+"/bids/sub-"+self.MW.Samri.animal_id,flush=True)
        if not os.path.exists(self.MW.Samri.bids_base+"/bids/sub-"+self.MW.Samri.animal_id):
            #pop up asking for the view if 4D data used
            msg_box = QMessageBox()
            msg_box.setWindowTitle("Animal ID not found")
            msg_box.setText("NO such Animal ID found!")
            msg_box.addButton("OK", QMessageBox.ActionRole)
            msg_box.exec()
            return
        for file in os.listdir(self.MW.Samri.bids_base+"/bids/sub-"+self.MW.Samri.animal_id):
            filename = os.fsdecode(file)
            if filename.startswith("ses-"):
                self.ui.comboBox_working_session.addItem(filename.split("ses-")[-1])

        self.ui.comboBox_register_key.addItems(["TurboRARE", "UTE", "TOF", "T1Flash", "T2TurboRARE",
                                     "T2TurboRAREhighRes", "T2MapMSME", "RAREInvRec",
                                     "TurboRARE3D", "T2starMapMGE"])

        self.ui.comboBox_tasks.addItems(["coronal", "sagittal", "axial"])

        # Explicit per-screen atlas/species choice (see mrid_utils/atlas_
        # switch.py's module docstring) -- SAMRI registers this session
        # against whatever's picked here, not whatever the live-
        # visualization "active atlas" happens to be (see samri_main.py's
        # _atlas_entry_for/get_values below).
        for atlas_id, entry in ATLASES.items():
            self.ui.comboBox_samriSpecies.addItem(entry['display_name'], userData=atlas_id)
        # default to the atlas/species picked on the Home page
        active = self.ui.comboBox_samriSpecies.findData(_paths.get('active_atlas'))
        if active >= 0:
            self.ui.comboBox_samriSpecies.setCurrentIndex(active)

        #fill spinbox
        self.ui.spinBox_num_threads.setValue(6) #int(os.cpu_count()-7)) #25
        self.ui.spinBox_num_threads.setRange(1, 8) #29

        # fill moving mask text line
        self.update_mov_mask_path()

        self.ui.pushButton_createMovMask.clicked.connect(self.create_mov_mask)
        self.ui.pushButton_register.clicked.connect(lambda: self.get_values(register=True))
        self.ui.pushButton_biascorrection.clicked.connect(lambda: self.get_values(biascorrection=True))

        self.ui.checkBox_mov_mask.toggled.connect(self.ui.pushButton_createMovMask.setEnabled)
        self.ui.checkBox_mov_mask.toggled.connect(self.ui.pushButton_browseMov.setEnabled)
        self.ui.checkBox_mov_mask.toggled.connect(self.ui.lineEdit_movMask.setEnabled)
        self.ui.pushButton_createMovMask.setEnabled(self.ui.checkBox_mov_mask.isChecked())

        self.ui.comboBox_working_session.currentIndexChanged.connect(self.update_mov_mask_path)
        self.ui.comboBox_register_key.currentIndexChanged.connect(self.update_mov_mask_path)

        self.ui.pushButton_regParams.clicked.connect(self.edit_registration_params)
        self.ui.checkBox_elastic.toggled.connect(self.update_registration_params_label)
        self.ui.checkBox_presurgery.toggled.connect(self.update_registration_params_label)
        self.update_registration_params_label()

    def edit_registration_params(self):
        dlg = registration_params.RegistrationParamsDialog(
            self.MW,
            elastic=self.ui.checkBox_elastic.isChecked(),
            presurgery=self.ui.checkBox_presurgery.isChecked())
        dlg.exec()
        self.update_registration_params_label()

    def update_registration_params_label(self, *_):
        """Shows which ANTs stages will run. With custom parameters saved,
        those decide the stages, so the Elastic checkbox is greyed out."""
        config = registration_params.load_config()
        custom = config is not None
        self.ui.checkBox_elastic.setEnabled(not custom)
        self.ui.checkBox_elastic.setToolTip(
            "Set by your custom Registration Parameters (reset them there to use this checkbox)."
            if custom else
            "Use elastic (deformable) registration instead of rigid/affine.")
        if custom:
            stages = registration_params.summary(config)
            self.ui.label_regParams.setText(f"Registration stages (custom): {stages}")
        else:
            default = registration_params.default_config(
                elastic=self.ui.checkBox_elastic.isChecked(),
                presurgery=self.ui.checkBox_presurgery.isChecked())
            stages = registration_params.summary(default)
            self.ui.label_regParams.setText(f"Registration stages (default): {stages}")

    def save_all_paths(self):
        """Persist the atlas/raw-data paths shown in this dock into
        paths_config.json -- "Save all paths" button. Only the two fields
        that actually correspond to a real paths_config.json key
        (atlas_folder, raw_base_samri); lineEdit_bru2_path isn't its own
        config key (it just starts out pre-filled from raw_base_samri, see
        connect_buttons above), so there's nothing distinct to persist for
        it here."""
        save_paths(
            atlas_folder=self.ui.lineEdit_atlas_path.toPlainText(),
            raw_base_samri=self.ui.lineEdit_base_path.toPlainText(),
        )

    def create_mov_mask(self):
        path = self.matches[0]
        self.MW.restart_gui(path, full_restart=False,label_file=False,data_view='coronal')
        self.ui.dockWidget_ephys.setVisible(False)
        self.ui.textEdit_SAMRI_reg.setVisible(True)
        self.MW.ButtonsGUI_Structural.initialize_segmentation(samri=True)

    def update_mov_mask_path(self):
        folder = (self.MW.Samri.bids_base + "/bids/sub-" + self.MW.Samri.animal_id
                  + "/ses-" + self.ui.comboBox_working_session.currentText() + "/anat")
        key = self.ui.comboBox_register_key.currentText()
        self.matches = [p for p in glob.glob(os.path.join(folder, f"*-{key}_*.nii.gz")) if '-mask' not in os.path.basename(p)]
        if not self.matches:
            self.ui.lineEdit_movMask.setText('No mask found: Browse or Create Mask')
            return
        mov_mask_path = self.matches[0][:-7] + "-mask.nii.gz"
        if os.path.exists(mov_mask_path):
            self.ui.lineEdit_movMask.setText(mov_mask_path)
        else:
            self.ui.lineEdit_movMask.setText('No mask found: Browse or Create Mask')

    def browse_path(self, text_edit,file=False):
        if file:
            folder = (self.MW.Samri.bids_base + "/bids/sub-" + self.MW.Samri.animal_id
                      + "/ses-" + self.ui.comboBox_working_session.currentText() + "/anat")
            path, _ = QtWidgets.QFileDialog.getOpenFileName(None,"Select Mask", folder ,"NIfTI files (*.nii.gz)")
        else:
            path = QtWidgets.QFileDialog.getExistingDirectory(self.MW, "Select Folder", text_edit.toPlainText())
        if path:
            text_edit.setText(path)

    def get_values(self, register=False, biascorrection=False):
        use_moving_mask = self.ui.checkBox_mov_mask.isChecked()

        if register and use_moving_mask:
            mask_path = self.ui.lineEdit_movMask.toPlainText()
            if not os.path.exists(mask_path):
                msg = QMessageBox()
                msg.setWindowTitle("Moving mask File not found")
                msg.setText("No moving mask File found")
                btn_create  = msg.addButton("Create\n moving mask", QMessageBox.ActionRole)
                btn_no_mask = msg.addButton("Registration\n without moving mask", QMessageBox.ActionRole)
                btn_no_mask.setMinimumWidth(200)
                btn_create.setMinimumWidth(150)
                msg.exec()
                if msg.clickedButton() == btn_create:
                    self.create_mov_mask()
                    return
                else:
                    use_moving_mask = False

        samri_input = {}
        samri_input["bru2_path"] =          self.ui.lineEdit_bru2_path.toPlainText()
        samri_input["base_path"] =          self.ui.lineEdit_base_path.toPlainText()
        samri_input["working_session"] =    [self.ui.comboBox_working_session.currentText()]
        samri_input["register_key"]=        [self.ui.comboBox_register_key.currentText()]
        samri_input["tasks"]=               [self.ui.comboBox_tasks.currentText()]
        samri_input["num_threads"]=         self.ui.spinBox_num_threads.value()
        samri_input["moving_img_mask_name"]=self.ui.lineEdit_movMask.toPlainText()
        samri_input["register"]=            register
        samri_input["presurgery"]=          self.ui.checkBox_presurgery.isChecked()
        samri_input["elastic"]=             self.ui.checkBox_elastic.isChecked()
        samri_input["atlas_folder"]=        self.ui.lineEdit_atlas_path.toPlainText()
        samri_input["moving_mask"]=         use_moving_mask
        samri_input["atlas_mask"]=          self.ui.checkBox_atlasmask.isChecked()
        samri_input["biascorrection"]=      biascorrection
        samri_input["atlas_id"]=            self.ui.comboBox_samriSpecies.currentData()
        # custom ANTs stages/parameters, if saved (else SAMRI's defaults)
        samri_input.update(registration_params.request_fields(registration_params.load_config()))

        if not atlas_switch.ensure_atlas_files_available(samri_input["atlas_id"], self.MW):
            return

        self.MW.start_registration(samri_input)


    def reject(self):
        return None
