# This Python file uses the following encoding: utf-8
"""The atlas region name shown under the pointer ("Show Brain Region while
Hovering") in the 2D views.

This used to run in full on every mouse-move event: a vtkPropPicker pick
(a hardware-selection render pass, ~3 ms), a brand-new text actor, and a
re-render of all three views (~8 ms) -- 60-120 times a second while the
pointer moves, enough to keep the UI thread close to fully busy. Now:

- mouse moves only record the latest position; the update runs at most
  once per frame (_FRAME_MS), for the latest position only;
- the voxel comes from the camera's display->world transform at the
  slice plane's depth, not a pick: ~0.3 ms;
- nothing happens while the pointer stays in the same voxel;
- each view keeps one label actor, in its own top-layer renderer, moved
  and re-texted in place;
- only the view under the pointer is re-rendered (plus, once, the view
  the label just left).

The label value is a single read of the label volume at that voxel
(mri_label_vol[z, y, x]) -- no search through the volume.
"""
import vtk
from PySide6.QtCore import QTimer

_FRAME_MS = 16

_pending = {}   # id(LoadMRI) -> (LoadMRI, view_name, render window, x, y)
_last = {}      # id(LoadMRI) -> (id(render window), (z, y, x))
_timer = None


def queue(lm, view_name, rw, x, y):
    global _timer
    _pending[id(lm)] = (lm, view_name, rw, x, y)
    if _timer is None:
        _timer = QTimer()
        _timer.setSingleShot(True)
        _timer.timeout.connect(_flush)
    if not _timer.isActive():
        _timer.start(_FRAME_MS)


def _flush():
    items = list(_pending.values())
    _pending.clear()
    for lm, view_name, rw, x, y in items:
        try:
            update(lm, view_name, rw, x, y)
        except Exception:
            import traceback
            traceback.print_exc()


def _voxel(lm, view_name, renderer, x, y):
    """[z, y, x] under display point (x, y), or None off the image."""
    # unproject at the depth of the slice plane (world z = 0, where the
    # image actors sit), so this is exact in perspective too
    fx, fy, _fz = renderer.GetActiveCamera().GetFocalPoint()
    renderer.SetWorldPoint(fx, fy, 0.0, 1.0)
    renderer.WorldToDisplay()
    depth = renderer.GetDisplayPoint()[2]
    renderer.SetDisplayPoint(x, y, depth)
    renderer.DisplayToWorld()
    wx, wy, _wz, w = renderer.GetWorldPoint()
    if w:
        wx, wy = wx / w, wy / w
    old = lm.slice_indices[0]
    spacing = lm.volumes[0].spacing
    shape = lm.volumes[0].slices[0].shape
    if view_name == "axial":
        zi, yi, xi = old[0], wy / spacing[1], shape[2] - 1 - wx / spacing[2]
    elif view_name == "coronal":
        zi, yi, xi = wy / spacing[0], old[1], shape[2] - 1 - wx / spacing[2]
    elif view_name == "sagittal":
        zi, yi, xi = wy / spacing[0], shape[1] - 1 - wx / spacing[1], old[2]
    else:
        return None
    vox = (int(zi), int(yi), int(xi))
    # the old picker only hit the image: off it, leave the label alone
    if not all(-0.5 <= v < n for v, n in zip((zi, yi, xi), shape)):
        return None
    return tuple(max(0, min(v, n - 1)) for v, n in zip(vox, shape))


def _text_point(lm, view_name, indices):
    """Same placement as TrajPlanning.visualize_regionname."""
    shape = lm.volumes[0].slices[0].shape
    sp = lm.volumes[0].spacing
    if view_name == 'axial':
        return ((shape[2] - indices[2]) * sp[2], indices[1] * sp[1], 1.1)
    if view_name == 'coronal':
        return ((shape[2] - indices[2]) * sp[2], indices[0] * sp[0], 1.1)
    return ((shape[1] - indices[1]) * sp[1], indices[0] * sp[0], 1.1)


def enabled(tp):
    """Hover labels on? The "Show Brain Region while Hovering" checkbox is
    the source of truth (TrajPlanning.show_label only gets set once the
    shank-line step runs, and can disagree with what the box shows)."""
    if tp is None or not hasattr(tp, 'tp_labels'):
        return False
    box = getattr(getattr(tp, 'ui', None), 'checkBox_brain_region', None)
    if box is not None:
        return box.isChecked()
    return bool(getattr(tp, 'show_label', False))


# one label per render window, in its own renderer on the top layer --
# independent of TrajPlanning's tp_renderer dict, which several steps
# reset or rebuild (the label used to vanish with it)
_labels = {}    # id(render window) -> (render window, renderer, actor)


def _label_for(rw, base_renderer):
    entry = _labels.get(id(rw))
    if entry is not None and entry[0] is rw and rw.HasRenderer(entry[1]):
        entry[1].SetActiveCamera(base_renderer.GetActiveCamera())
        return entry[2]
    ren = vtk.vtkRenderer()
    ren.InteractiveOff()            # never the renderer a click/pick lands on
    layers = max(rw.GetNumberOfLayers(), 3)
    rw.SetNumberOfLayers(layers)
    ren.SetLayer(layers - 1)
    ren.SetActiveCamera(base_renderer.GetActiveCamera())
    actor = vtk.vtkBillboardTextActor3D()
    prop = actor.GetTextProperty()
    prop.SetColor(1, 1, 1)
    prop.SetFontSize(10)
    prop.BoldOn()
    prop.SetJustificationToCentered()
    actor.VisibilityOff()
    ren.AddActor(actor)
    rw.AddRenderer(ren)
    _labels[id(rw)] = (rw, ren, actor)
    return actor


def clear(render=True):
    """Hide every hover label (checkbox unticked, pointer left a view)."""
    for rw, _ren, actor in list(_labels.values()):
        if actor.GetVisibility():
            actor.VisibilityOff()
            if render:
                rw.Render()
    _last.clear()


def update(lm, view_name, rw, x, y):
    tp = getattr(lm, 'TrajPlanning', None)
    if not enabled(tp) or getattr(lm, 'picking_insertion_point', False):
        clear()
        return
    renderer = rw.GetInteractor().FindPokedRenderer(x, y) if rw.GetInteractor() else None
    if renderer is None or not renderer.GetInteractive():
        renderer = rw.GetRenderers().GetFirstRenderer()
    vox = _voxel(lm, view_name, renderer, x, y)
    if vox is None:
        return
    key = id(lm)
    if _last.get(key) == (id(rw), vox):
        return  # same voxel: nothing to redraw
    z, yy, xx = vox
    if hasattr(tp, 'mri_label_vol'):
        value = tp.mri_label_vol[z, yy, xx]
    else:
        value = lm.volumes[0].slices[0][z, yy, xx]
    entry = tp.tp_labels.get(value) if hasattr(tp.tp_labels, 'get') else tp.tp_labels[value]
    region_name = entry[4] if entry is not None else ""
    if int(value) == 0:
        region_name = ""   # background ("Clear Label" in ITK-SNAP files)

    actor = _label_for(rw, renderer)
    # one label at a time: hide the ones in the other views
    for other_rw, _ren, other in list(_labels.values()):
        if other_rw is not rw and other.GetVisibility():
            other.VisibilityOff()
            other_rw.Render()
    if actor.GetInput() != str(region_name):
        actor.SetInput(f"{region_name}")
    actor.SetPosition(*_text_point(lm, view_name, vox))
    actor.SetVisibility(bool(region_name))
    _last[key] = (id(rw), vox)
    rw.Render()
