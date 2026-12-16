# This Python file uses the following encoding: utf-8
"""What each Claude tool does inside IMPLAnT (names and schemas:
tool_specs.py). Every handler runs on the Qt main thread (server.py) and
returns a list of MCP content items, or raises ToolError.

Anything that can open a modal dialog (loading a session, starting
trajectory planning) is queued with QTimer.singleShot(0, ...) and the
handler returns straight away: a modal dialog runs its own event loop,
and the reply to Claude must not wait for the user to click it.
get_state reports those dialogs so Claude can tell the user.
"""
import base64
import os

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QTimer, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QLabel,
                               QMessageBox, QProgressDialog)

from claude_link import protocol

MAX_SCREENSHOT_WIDTH = 1600


class ToolError(Exception):
    """Shown to Claude as a failed tool call with this message."""


# -- helpers ---------------------------------------------------------------

def main_windows():
    return [w for w in QApplication.topLevelWidgets()
            if hasattr(w, 'process_nav') and hasattr(w, 'ui')]


def current_window():
    """The IMPLAnT window on screen. Trajectory planning and localization
    can each have their own MainWindow (gui_utils/peer_window.py); only
    one is visible at a time."""
    windows = main_windows()
    active = QApplication.activeWindow()
    if active in windows:
        return active
    visible = [w for w in windows if w.isVisible()]
    if visible:
        return visible[0]
    if windows:
        return windows[0]
    raise ToolError("No IMPLAnT window is open.")


def _load_mri(mw):
    lm = getattr(mw, 'LoadMRI', None)
    if lm is None or not getattr(lm, 'volumes', None) or 0 not in lm.volumes:
        return None
    return lm


def _traj(mw):
    lm = getattr(mw, 'LoadMRI', None)
    return getattr(lm, 'TrajPlanning', None) if lm is not None else None


def _label_at(mw, x0, y0, z0):
    """Atlas region name at a 0-based voxel, as the hover label finds it
    (gui_utils/hover_region.py), or None."""
    tp = _traj(mw)
    labels = getattr(tp, 'tp_labels', None) if tp is not None else None
    if labels is None:
        return None
    try:
        if hasattr(tp, 'mri_label_vol'):
            value = tp.mri_label_vol[z0, y0, x0]
        else:
            value = mw.LoadMRI.volumes[0].slices[0][z0, y0, x0]
    except (IndexError, AttributeError):
        return None
    if int(value) == 0:
        return None
    entry = labels.get(value) if hasattr(labels, 'get') else labels[value]
    return entry[4] if entry is not None else None


def _ref_names(mw):
    tp = _traj(mw)
    if tp is not None and hasattr(tp, 'ref_names'):
        return list(tp.ref_names())
    return ["Bregma", "Lambda"]


def _dialogs():
    """Open dialogs/message boxes: the user's to answer."""
    out = []
    for w in QApplication.topLevelWidgets():
        if not w.isVisible() or not isinstance(w, QDialog) or isinstance(w, QProgressDialog):
            continue
        d = {'title': w.windowTitle(), 'modal': w.isModal(), 'type': type(w).__name__}
        if isinstance(w, QMessageBox):
            d['text'] = w.text()
            d['buttons'] = [b.text() for b in w.buttons()]
        else:
            labels = [l.text() for l in w.findChildren(QLabel) if l.isVisible() and l.text()]
            if labels:
                d['text'] = ' | '.join(labels)[:600]
            d['buttons'] = [b.text() for b in w.findChildren(QAbstractButton)
                            if b.isVisible() and b.text()][:12]
        out.append(d)
    return out


def _busy(mw):
    """What IMPLAnT is busy with, or None."""
    if getattr(mw, '_loading_trajectory', False):
        return "loading trajectory planning"
    from gui_utils.busy_overlay import BusyOverlay
    for overlay in mw.findChildren(BusyOverlay):
        if overlay.isVisible():
            msg = getattr(overlay, 'message', None) or getattr(overlay, '_message', None)
            return str(msg) if msg else "working"
    for w in QApplication.topLevelWidgets():
        if isinstance(w, QProgressDialog) and w.isVisible():
            return f"{w.labelText()} ({w.value()}%)"
    return None


def _png_b64(image):
    if image.width() > MAX_SCREENSHOT_WIDTH:
        image = image.scaledToWidth(MAX_SCREENSHOT_WIDTH, Qt.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    image.save(buf, 'PNG')
    return base64.b64encode(bytes(data)).decode('ascii')


def _vtk_image(widget):
    """What a VTK view shows, as a QImage (Qt's grab() gives black there)."""
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy
    rw = widget.GetRenderWindow()
    rw.Render()
    f = vtk.vtkWindowToImageFilter()
    f.SetInput(rw)
    f.SetInputBufferTypeToRGB()
    f.ReadFrontBufferOff()
    f.Update()
    out = f.GetOutput()
    w, h, _ = out.GetDimensions()
    arr = vtk_to_numpy(out.GetPointData().GetScalars()).reshape(h, w, 3)[::-1].copy()
    return QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888).copy()


def _views(mw):
    lm = _load_mri(mw)
    return lm.vtk_widgets.get(0, {}) if lm is not None and hasattr(lm, 'vtk_widgets') else {}


# -- tools -------------------------------------------------------------------

def get_state(mw, args):
    nav = mw.process_nav
    state = {
        'page': 'home' if nav.on_home() else nav.current_process(),
        'loaded': {k: nav.is_loaded(k) for k in ('samri', 'trajectory', 'localization', 'ephys')},
        'busy': _busy(mw),
        'dialogs': _dialogs(),
    }
    lm = _load_mri(mw)
    if lm is not None:
        vol = lm.volumes[0]
        shape = vol.slices[0].shape          # z, y, x
        sz, sy, sx = (vol.spacing or (None, None, None))[:3]
        state['image'] = {
            'file': vol.file_path,
            'size_voxels_xyz': [int(shape[2]), int(shape[1]), int(shape[0])],
            'voxel_size_mm_xyz': [sx, sy, sz],
            'is_4d': bool(vol.is_4d),
        }
        z0, y0, x0 = (int(v) for v in lm.slice_indices[0][:3])
        cursor = {'x': x0 + 1, 'y': y0 + 1, 'z': z0 + 1}
        region = _label_at(mw, x0, y0, z0)
        if region:
            cursor['region'] = region
        state['cursor'] = cursor
    tp = _traj(mw)
    if tp is not None:
        from mrid_utils.atlas_registry import ATLASES
        atlas_id = getattr(tp, 'active_atlas_id', None)
        names = _ref_names(mw)
        traj = {
            'atlas_id': atlas_id,
            'atlas': ATLASES.get(atlas_id, {}).get('display_name'),
            'atlas_space': bool(getattr(tp, 'use_atlas_space', False)),
            'step': ('reference points' if tp.ui.stackedWidget_trajectoryplanning.currentIndex() == 0
                     else 'shanks'),
            'reference_names': names,
            'shanks': tp.ui.comboBox_Shanks.count(),
        }
        for name, attr in zip(names, ('coords_bregma', 'coords_lambda')):
            v = getattr(tp, attr, None)
            if v is not None:
                traj[f'{name} voxel_xyz'] = [int(c) + 1 for c in v]
        ref = getattr(tp, 'coords_bregma', None)
        if ref is not None and lm is not None and 'cursor' in state:
            c = state['cursor']
            sx, sy, sz = state['image']['voxel_size_mm_xyz']
            # image axes (RAS: +x right, +y anterior, +z up); not corrected
            # for head tilt -- IMPLAnT's own planning readouts do that
            traj[f'cursor_from_{names[0]}_mm'] = {
                'right': round((c['x'] - 1 - ref[0]) * sx, 3),
                'anterior': round((c['y'] - 1 - ref[1]) * sy, 3),
                'up': round((c['z'] - 1 - ref[2]) * sz, 3),
            }
        state['trajectory_planning'] = traj
    state['windows'] = len(main_windows())
    return [protocol.json_text(state)]


def list_recent_sessions(mw, args):
    kind = args.get('kind')
    sessions = mw._load_session_state()
    out = []
    for k, entries in sessions.items():
        if kind and k != kind:
            continue
        for i, e in enumerate(entries):
            item = {'kind': k, 'index': i, 'opened': e.get('timestamp')}
            for key in ('path', 'animal_id', 'atlas_id', 'use_atlas_space'):
                if e.get(key) is not None:
                    item[key] = e[key]
            if e.get('path'):
                item['exists'] = os.path.exists(e['path'])
            out.append(item)
    out.sort(key=lambda d: d.get('opened') or '', reverse=True)
    return [protocol.json_text(out)]


def _recent_entry(mw, kind, index):
    entries = mw._load_session_state().get(kind, [])
    if not 0 <= index < len(entries):
        raise ToolError(f"No recent {kind} session #{index} (there are {len(entries)}).")
    entry = entries[index]
    path = entry.get('path')
    if path and not os.path.exists(path):
        raise ToolError(f"That session's file no longer exists: {path}")
    return entry


_PROCESS_OF_KIND = {'trajectory': 'trajectory', 'mri': 'localization', 'overlay': 'localization',
                    'manual_localization': 'localization',
                    'samri': 'samri', 'ephys': 'ephys'}


def _show_process(mw, page):
    """Like clicking a top-bar button, without its 'new or recent?'
    question. May switch to the peer window; returns the window that now
    shows the page."""
    nav = mw.process_nav
    if page == 'home':
        nav.go_home()
        return mw
    link = getattr(mw, 'peer_link', None)
    if link is not None and link.should_switch(page):
        if link.switch_to_peer(page):
            peer = link.peer
            peer.process_nav._browsing = page
            peer.process_nav.go_to(page)
            peer.process_nav.refresh()
            return peer
    nav._browsing = page
    nav.go_to(page)
    nav.refresh()
    return mw


def open_recent_session(mw, args):
    kind, index = args['kind'], int(args['index'])
    entry = _recent_entry(mw, kind, index)
    target = mw
    if kind in _PROCESS_OF_KIND:
        target = _show_process(mw, _PROCESS_OF_KIND[kind])
    QTimer.singleShot(0, lambda: target._restore_session_entry(kind, dict(entry)))
    what = entry.get('path') or entry.get('animal_id')
    return [protocol.text(f"Opening {kind} session: {what}. Follow it with get_state.")]


def list_atlases(mw, args):
    from mrid_utils.atlas_registry import ATLASES, reference_names
    from mrid_utils import atlas_switch
    from paths_config import _paths
    out = []
    for atlas_id, e in ATLASES.items():
        present = all(os.path.exists(os.path.join(_paths['atlas_folder'], atlas_switch._file_path(e, key)))
                      for key in e.get('files', {}))
        out.append({'id': atlas_id, 'name': e.get('display_name'), 'species': e.get('species'),
                    'downloaded': present, 'reference_points': list(reference_names(e))})
    return [protocol.json_text(out)]


def plan_on_atlas(mw, args):
    from mrid_utils.atlas_registry import ATLASES
    from mrid_utils import atlas_switch
    from paths_config import _paths
    atlas_id = args['atlas_id']
    entry = ATLASES.get(atlas_id)
    if entry is None:
        raise ToolError(f"Unknown atlas {atlas_id!r}; see list_atlases.")
    target = _show_process(mw, 'trajectory')

    def start():
        if not atlas_switch.ensure_atlas_files_available(atlas_id, target):
            return
        template = os.path.join(_paths['atlas_folder'], atlas_switch._file_path(entry, 'atlas_template'))
        data = (template, [], None, atlas_id, True)
        target._save_session_state('trajectory', path=template, another=[], spacing=None,
                                   transform_path=None, atlas_id=atlas_id, use_atlas_space=True)
        target._start_trajectory_planning_work(data, None)

    QTimer.singleShot(0, start)
    return [protocol.text(f"Starting trajectory planning on {entry['display_name']}. "
                          "Follow it with get_state; IMPLAnT will ask the user for the "
                          "shank setup.")]


def go_to(mw, args):
    _show_process(mw, args['page'])
    return [protocol.text(f"Showing {args['page']}.")]


def set_cursor(mw, args):
    lm = _load_mri(mw)
    if lm is None:
        raise ToolError("No image is loaded, so there is no cursor.")
    shape = lm.volumes[0].slices[0].shape
    x, y, z = int(args['x']), int(args['y']), int(args['z'])
    size = (shape[2], shape[1], shape[0])
    if not all(1 <= v <= n for v, n in zip((x, y, z), size)):
        raise ToolError(f"Out of range: the image is {size[0]} x {size[1]} x {size[2]} voxels (1-based).")
    spins = [lm.cursor_ui.get(f'spin_{a}0') for a in 'xyz']
    if any(s is None for s in spins):
        raise ToolError("The cursor isn't available in this view.")
    for spin, v in zip(spins, (x, y, z)):
        spin.setValue(v)   # each spin box moves the cursor (core/cursor.py)
    out = {'x': x, 'y': y, 'z': z}
    region = _label_at(mw, x - 1, y - 1, z - 1)
    if region:
        out['region'] = region
    return [protocol.json_text(out)]


def screenshot(mw, args):
    target = args.get('target', 'window')
    if target == 'window':
        image = mw.grab().toImage()
        dpr = image.devicePixelRatio()
        image.setDevicePixelRatio(1.0)
        painter = QPainter(image)
        for widget in _views(mw).values():
            if not widget.isVisible() or widget.width() < 2:
                continue
            try:
                shot = _vtk_image(widget)
            except Exception:
                continue
            top_left = widget.mapTo(mw, QPoint(0, 0))
            rect_w, rect_h = int(widget.width() * dpr), int(widget.height() * dpr)
            painter.drawImage(int(top_left.x() * dpr), int(top_left.y() * dpr),
                              shot.scaled(rect_w, rect_h))
        painter.end()
    else:
        widget = _views(mw).get(target)
        if widget is None or not widget.isVisible():
            raise ToolError(f"The {target} view isn't showing (load an image first).")
        image = _vtk_image(widget)
    return [protocol.image_png(_png_b64(image))]


TOOL_HANDLERS = {
    'get_state': get_state,
    'list_recent_sessions': list_recent_sessions,
    'open_recent_session': open_recent_session,
    'list_atlases': list_atlases,
    'plan_on_atlas': plan_on_atlas,
    'go_to': go_to,
    'set_cursor': set_cursor,
    'screenshot': screenshot,
}
