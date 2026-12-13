# This Python file uses the following encoding: utf-8
"""MRI-space trajectory planning: TrajectoryPlanningMri.

Rather than duplicating TrajectoryPlanning's own __init__ (and its handful
of other directly-defined methods -- update_voxel_spinbox_ranges,
open_3d_window, the show_*_popup family), this class INHERITS from
TrajectoryPlanning itself, placed LAST in the base list. Python's C3 MRO
then resolves every method this rewrite overrode (in RenderingMri/
TpRegistrationMri/ElecGeometryMri/ShankRenderingMri, each listed BEFORE
TrajectoryPlanning below) to its MRI-space version, while every method
TrajectoryPlanning defines directly -- or inherits unmodified from
CoordTransform/DfxGeometry -- resolves through TrajectoryPlanning exactly
as it always has. trajectory_planning.py itself is not modified by any of
this; this class only reads it, same as every other file in this rewrite.

See https://docs.python.org/3/tutorial/classes.html#multiple-inheritance
(C3 linearization) for why placing the *Mri mixins before TrajectoryPlanning
resolves consistently even though TrajectoryPlanning itself is built from
the very (non-Mri) classes those mixins subclass -- verified by hand for
this exact base list before writing this file.
"""

from trajectory_planning.trajectory_planning import TrajectoryPlanning
from trajectory_planning.rendering_mri import RenderingMri
from trajectory_planning.registration_mri import TpRegistrationMri
from trajectory_planning.electrode_mri import ElecGeometryMri
from trajectory_planning.shank_mri import ShankRenderingMri
from mrid_utils.atlas_registry import DEFAULT_ATLAS


class TrajectoryPlanningMri(RenderingMri, TpRegistrationMri, ElecGeometryMri, ShankRenderingMri, TrajectoryPlanning):
    def __init__(self, MW, ui, file_names, transformPath):
        # file_names[3] (if present) is the atlas/species chosen in
        # trajectory_planning/file_input_output.py's FileInput dialog (or
        # restored from a saved session -- see main_window.py's 'trajectory'
        # session-reload branch). TrajectoryPlanning.__init__ only ever
        # indexes file_names[0]/[1] (main/second file), so this extra
        # element passes through it untouched. Stored BEFORE super().
        # __init__ since build_mri_label_overlay (registration_mri.py) can
        # run as early as do_get_shank_line, which happens well before any
        # method defined directly on this class would get a chance to set it.
        self.active_atlas_id = file_names[3] if len(file_names) > 3 else DEFAULT_ATLAS
        # the atlas's own names for its two reference points in the UI
        # (EBZ/AP ref for the macaque atlas; Bregma/Lambda restores) -- see
        # gui_utils/reference_labels.py
        from gui_utils import reference_labels
        reference_labels.relabel(reference_labels.trajectory_page(ui), self.ref_names())

        # Atlas-space-only planning: no subject MRI, no SAMRI registration
        # -- the atlas is its own "subject". Set before super().__init__()
        # for the same reason as active_atlas_id above: TrajectoryPlanning.
        # __init__ reads this (coord_transform.py's get_atlas_coords /
        # _get_atlas_coords_impl) before any method defined directly on
        # this class would get a chance to set it.
        self.use_atlas_space = file_names[4] if len(file_names) > 4 else False

        # Attached BEFORE super().__init__() for the same reentrancy reason
        # as active_atlas_id/use_atlas_space above, and it matters even more
        # here: in atlas-space-only mode, TrajectoryPlanning.__init__ queues
        # a QTimer.singleShot(0, self._auto_fill_bregma_lambda_atlas_space)
        # and then opens the "Step 1" popup. That popup used to be modal
        # (QMessageBox.exec()); its nested Qt event loop fired the 0ms timer
        # immediately. It is modeless now (gui_utils/step_popup.py), but
        # other modal dialogs can still do the same. The timer drives
        # _auto_fill_bregma_lambda_atlas_space -> get_shank_line ->
        # do_get_shank_line -> VisualisationMri.load_atlas all the way
        # through to completion while TrajectoryPlanning.__init__ (and thus
        # this whole constructor) is still on the stack. load_atlas reads
        # self.MW.LoadMRI.TrajPlanning (visualisation3D_mri.py) to get back
        # to this same instance -- if that assignment is still queued for
        # after super().__init__() returns, it isn't set yet and that lookup
        # raises AttributeError. self.LoadMRI isn't set until inside
        # TrajectoryPlanning.__init__ (self.LoadMRI = MW.LoadMRI), so this
        # assigns straight onto MW.LoadMRI instead; it's the same object.
        MW.LoadMRI.TrajPlanning = self

        # None of RenderingMri/TpRegistrationMri/ElecGeometryMri/
        # ShankRenderingMri define __init__, so this resolves straight to
        # TrajectoryPlanning.__init__ unchanged -- trajectory_planning.py
        # itself is still not modified (see module docstring above).
        # setup_misalignment_controls (rendering_mri.py) wires up
        # dial_missalignment/doubleSpinBox_missalignment (page_5,
        # groupBox_80), which only exists in this MRI-space rewrite.
        super().__init__(MW, ui, file_names, transformPath)
        self.setup_misalignment_controls()
