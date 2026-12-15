# This Python file uses the following encoding: utf-8
from vtkmodules.vtkFiltersSources import vtkRegularPolygonSource
from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
from gui_utils import step_popup
import numpy as np
from scipy import ndimage
import vtk
import SimpleITK as sitk
from PySide6 import QtWidgets
import os
from PySide6.QtWidgets import QWidget,QVBoxLayout, QMessageBox
from PySide6.QtCore import Qt, QTimer
import sys
from paths_config import _paths
import ants
from PySide6.QtWidgets import QTableWidgetItem
from trajectory_planning.visualisation3D import Visualisation3D
from core.registration import Registration
import re

from mrid_utils.channel_mapper import plot_dwi_1D_cross_section
import nibabel as nib
from PySide6.QtGui import QPixmap, QIcon, QColor
from gui_utils.busy_overlay import BusyOverlay
from itertools import groupby
from trajectory_planning.coord_transform import CoordTransform
from trajectory_planning.rendering import Rendering
from trajectory_planning.registration import TpRegistration
from trajectory_planning.electrode import ElecGeometry
from trajectory_planning.shank import ShankRendering, NEON_COLORS, _make_color_icon
from trajectory_planning.dfx_geometry import DfxGeometry
from trajectory_planning.shank_sidebar import ShankSidebarWidget
from trajectory_planning.channel_regions import ChannelRegionsToggle
from trajectory_planning.measure_tool import MeasureTool
from trajectory_planning.tools_column import ToolsColumnToggle
from trajectory_planning.custom_slice import CustomSlice
from trajectory_planning_3d.window import TrajectoryPlanning3DWindow

## EVERYTHING IS WRITTEN WRT XYZ (not zyx)

class TrajectoryPlanning(CoordTransform, Rendering, TpRegistration, ElecGeometry, ShankRendering, DfxGeometry):
    def __init__(self,MW,ui,file_names,transformPath):
        self.MW = MW
        self.ui = ui
        self.LoadMRI = MW.LoadMRI
        self.ui.stackedWidget_trajectoryplanning.setCurrentIndex(0)

        self.main_file = file_names[0]
        self.second_file = file_names[1]
        self.second_file_layer_index = None
        self.mask_idx = None
        self.shank_number = 0
        self.line_actor = {}
        self.line_actor[self.shank_number] = {}
        self.label_actor = {}
        self.label_actor[self.shank_number] = {}

        if self.second_file:
            self.second_file = self.register_to_main_img(self.second_file)

        self.ui.pushButton_tp_bregma.clicked.connect(self.get_bregma)
        self.ui.pushButton_tp_lambda.clicked.connect(self.get_lambda)
        self.ui.pushButton_coronalView.clicked.connect(lambda checked: self.change_view_coronal(checked))
        self.ui.pushButton_sagittalView.clicked.connect(lambda checked: self.change_view_sagittal(checked))
        self.ui.pushButton_axialView.clicked.connect(lambda checked: self.change_view_axial(checked))

        self.tp3d_window = None
        self.ui.pushButton_tp_3d.clicked.connect(self.open_3d_window)

        self.selecting_point = False
        self.show_label = False
        self.point_actor_bregma = {}
        self.point_actor_lambda = {}
        self.point_actor_deep = {}
        self.point_actor_insert = {}
        self.point_actor_deep[self.shank_number] = {}
        self.point_actor_insert[self.shank_number] = {}
        self.text_actor = {}
        self.clicked_viewname = "axial"

        self.coords_bregma = None
        self.coords_lambda = None
        # [shank] -> array
        self.coords_deepest_point = {}
        self.coords_insert_point= {}
        self.mri_deep = {}
        self.mri_insert = {}
        self.direction_atlas = {}
        self.channel_points = {}
        self.coords_deepest_point[self.shank_number] = None
        self.coords_insert_point[self.shank_number] = None
        self.mri_deep[self.shank_number] = None
        self.mri_insert[self.shank_number] = None
        self.direction_atlas[self.shank_number] = None
        self.channel_points[self.shank_number] = []
        self.atlas_shank_end = {}
        self.atlas_shank_end[self.shank_number] = None
        # [shank] -> 'ap' | 'rl' | None -- which checkBox_constraint_90deg/
        # _coronal mode (if any) this shank is locked to. Per-shank so
        # constraining one shank's plane doesn't leak onto any other --
        # the two checkboxes just display/drive whichever shank is
        # currently selected (see ShankRendering.select_shank and
        # ElecGeometryMri.enforce_constraint_90deg/_coronal).
        self.shank_constraint = {}
        self.shank_constraint[self.shank_number] = None

        self.transform_path = transformPath

        # insertion-point refinement page (page_31, stackedWidget_
        # trajectoryplanning index 2) state -- see electrode.py.
        # self.LoadMRI.volumes[0] is still the resampled MRI working volume
        # here (get_atlas_coords below builds movingImg_resampled from this
        # exact same volume) -- captured now, before do_get_shank_line's
        # atlas swap, since MW.data_pre_resampled is a DIFFERENT file (the
        # original, non-resampled scan, only ever used elsewhere for
        # filename display) and loading that instead would silently put
        # mri_insert/mri_deep on the wrong voxel grid.
        self._mri_working_volume_path = self.LoadMRI.volumes[0].file_path
        self._insertion_confirmed = set()
        self._insertion_guide_actor = {}
        self._insertion_guide_t_max = {}
        # [shank] -> t (along _insertion_direction_mri, from mri_deep) of
        # the ORIGINAL page_6 auto-guessed insertion point, set once the
        # first time this shank's guide line is drawn and never
        # overwritten again (see _draw_insertion_guide_line_mri) -- the
        # floor pick_insertion_point_from_click clamps clicks to, so a
        # refinement click can never land at or below the deepest point
        # (t=0, insert == deep) or walk the insertion point back in past
        # where the auto-guess already put it.
        self._insertion_min_t = {}
        self._insertion_direction_mri = {}
        self._mri_marker_actor = {'deep': {}, 'insert': {}}
        self._overlay_layers_reloaded = False
        self.LoadMRI.picking_insertion_point = False

        self.LoadMRI.tp_imgvtk = {}
        self.LoadMRI.tp_actor = {}
        # created here (not just later in do_get_shank_line/create_edge_mask)
        # because TrajectoryPlanningMri.__init__ calls setup_misalignment_
        # controls -> _ensure_top_renderer right after this constructor
        # returns, well before do_get_shank_line ever runs -- that needs
        # tp_renderer to already exist. do_get_shank_line's own reset of
        # this dict later is harmless: hide_misalignment_guide_line() (MRI
        # workflow) already removes this actor first.
        self.LoadMRI.tp_renderer = {}

        self.movingidx_bregma, self.movingidx_lambda, atlas_distance = self.get_atlas_coords(self.LoadMRI.volumes[0],transformPath)
        self.ui.spinBox_atlas_bregma_x.setValue(self.movingidx_bregma[0]+1)
        self.ui.spinBox_atlas_bregma_y.setValue(self.movingidx_bregma[1]+1)
        self.ui.spinBox_atlas_bregma_z.setValue(self.movingidx_bregma[2]+1)
        self.ui.spinBox_atlas_lambda_x.setValue(self.movingidx_lambda[0]+1)
        self.ui.spinBox_atlas_lambda_y.setValue(self.movingidx_lambda[1]+1)
        self.ui.spinBox_atlas_lambda_z.setValue(self.movingidx_lambda[2]+1)
        self.ui.doubleSpinBox_distanceAtlas.setValue(atlas_distance)

        if getattr(self, 'use_atlas_space', False):
            # No real skull to click bregma/lambda on -- the atlas's own
            # coordinates (already converted into the displayed grid by
            # get_atlas_coords above) ARE bregma/lambda, exactly. Deferred
            # (QTimer.singleShot(0, ...), not called directly here): this
            # constructor runs inside main_window.py's
            # _start_trajectory_planning_work, underneath a BusyOverlay that
            # only gets closed once this whole call chain returns -- calling
            # get_shank_line (a modal QDialog) synchronously here would pop
            # it up while the overlay's keepalive timer is still re-raising
            # itself on top every 100ms. Queuing this for the next event-loop
            # iteration instead runs it after that overlay.close() call.
            QTimer.singleShot(0, self._auto_fill_bregma_lambda_atlas_space)

        self.ui.spinBox_tp_bregma_x.valueChanged.connect(self.change_bregma)
        self.ui.spinBox_tp_bregma_y.valueChanged.connect(self.change_bregma)
        self.ui.spinBox_tp_bregma_z.valueChanged.connect(self.change_bregma)
        self.ui.spinBox_tp_lambda_x.valueChanged.connect(self.change_lambda)
        self.ui.spinBox_tp_lambda_y.valueChanged.connect(self.change_lambda)
        self.ui.spinBox_tp_lambda_z.valueChanged.connect(self.change_lambda)

        self.ui.pushButton_tp_next0.clicked.connect(lambda _: self.ask_paint_forbidden_areas())
        self.ui.pushButton_paint_done.clicked.connect(lambda _: self.get_shank_line(transformPath))
        self.ui.pushButton_paint_done.setToolTip(
            "Finish marking forbidden regions and continue to shank geometry")
        #spinBox.setKeyboardTracking(False)
        self.ui.spinBox_tp_insert_x.setKeyboardTracking(False)
        self.ui.spinBox_tp_insert_y.setKeyboardTracking(False)
        self.ui.spinBox_tp_insert_z.setKeyboardTracking(False)
        self.ui.spinBox_tp_deep_x.setKeyboardTracking(False)
        self.ui.spinBox_tp_deep_y.setKeyboardTracking(False)
        self.ui.spinBox_tp_deep_z.setKeyboardTracking(False)
        self.ui.spinBox_tp_insert_x.valueChanged.connect(self.change_insert_point)
        self.ui.spinBox_tp_insert_y.valueChanged.connect(self.change_insert_point)
        self.ui.spinBox_tp_insert_z.valueChanged.connect(self.change_insert_point)
        self.ui.spinBox_tp_deep_x.valueChanged.connect(self.change_deepest_point)
        self.ui.spinBox_tp_deep_y.valueChanged.connect(self.change_deepest_point)
        self.ui.spinBox_tp_deep_z.valueChanged.connect(self.change_deepest_point)

        self.update_voxel_spinbox_ranges()

        #pyl detection using dwi
        self.ui.pushButton_PyLdetection.clicked.connect(self.show_canvas)

        self.shank_colors = {0: 0}  # shank_idx → NEON_COLORS index, default neon green
        self.shank_geometry_mode = "uniform"  # matches ShankSetupDialog.get_values()'s {'uniform', 'custom'}
        self._insertion_popup_shown = False
        self._geometry_popup_shown = False

        # ShankRendering UI setup
        self.ui.comboBox_Shanks.addItem("Shank 1")
        self.ui.comboBox_Shanks.setItemData(0, 0)
        self.ui.comboBox_Shanks.setItemIcon(0, _make_color_icon(0))
        self.ui.comboBox_tpColor.blockSignals(True)
        for i, (name, _, _) in enumerate(NEON_COLORS):
            self.ui.comboBox_tpColor.addItem(_make_color_icon(i), name)
        self.ui.comboBox_tpColor.setCurrentIndex(0)
        self.ui.comboBox_tpColor.blockSignals(False)
        self.ui.comboBox_tpColor.currentIndexChanged.connect(self.change_shank_color)

        self.ui.pushButton_addShank.clicked.connect(self.add_shank)
        self.ui.comboBox_Shanks.currentIndexChanged.connect(self.select_shank)
        self.ui.pushButton_removeShank.clicked.connect(self.remove_shank)
        self.ui.pushButton_SaveTraj.clicked.connect(lambda _: self.enter_insertion_refinement_page())
        self._traj_from_coords_dlg = None
        self.ui.pushButton_trajFromCoords.clicked.connect(self._open_traj_from_coords)

        # page_31 (insertion-point refinement) setup -- comboBox_insertion_shank
        # mirrors comboBox_Shanks/comboBox_geometry_shanks, but drives shank
        # switching itself (_switch_insertion_shank_mri) rather than
        # select_shank, since this page displays the MRI, not the atlas.
        # spinBox_insertion_* are read-only displays kept in sync by
        # pick_insertion_point_from_click/_switch_insertion_shank_mri.
        self.ui.comboBox_insertion_shank.clear()
        self.ui.comboBox_insertion_shank.addItem("Shank 1")
        self.ui.comboBox_insertion_shank.setItemData(0, 0)
        self.ui.comboBox_insertion_shank.setItemIcon(0, _make_color_icon(0))
        self.ui.comboBox_insertion_shank.currentIndexChanged.connect(self._switch_insertion_shank_mri)
        # spinBox_insertion_x/y/z always display native-MRI-space voxel
        # indices (see electrode.py's insertion-refinement page), unlike the
        # atlas-ranged spinBox_tp_insert_* -- self.LoadMRI.volumes[0] is
        # still the subject's own MRI at this point in __init__, before the
        # atlas swap below, so its shape is the right one to range against.
        mri_shape = self.LoadMRI.volumes[0].slices[0].shape  # zyx
        for sb, maximum in ((self.ui.spinBox_insertion_x, mri_shape[2]),
                             (self.ui.spinBox_insertion_y, mri_shape[1]),
                             (self.ui.spinBox_insertion_z, mri_shape[0])):
            sb.setMaximum(maximum)
            sb.setReadOnly(True)
            sb.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.ui.textEdit_5.setPlainText(
            "Click directly in the 2D views to set each shank's insertion "
            "point -- it will snap onto that shank's own trajectory line. "
            "Use NEXT (or the dropdown above) to move to the next shank.")
        self.ui.pushButton_nextShank.clicked.connect(self.on_next_shank_clicked)

        # widget_tp_sidebar is an empty placeholder in the .ui (native
        # QWidget, no layout) -- populate it the same way widget_dfx is
        # populated in init_dfx_geometry.
        self.shank_sidebar = ShankSidebarWidget(self)
        sidebar_layout = QVBoxLayout(self.ui.widget_tp_sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.addWidget(self.shank_sidebar)
        self.shank_sidebar.refresh()
        self.channel_regions = ChannelRegionsToggle(self)
        self.measure_tool = MeasureTool(self)
        self.tools_column = ToolsColumnToggle(self)
        self.custom_slice = CustomSlice(self)
        self.ui.pushButton_saveassvg.clicked.connect(self.save_all_svg)

        self.init_dfx_geometry()

        # comboBox_Shanks.currentIndexChanged is only connected above, after
        # "Shank 1" was already added -- Qt doesn't re-fire the signal for
        # that, so select_shank(0) has to be called explicitly to actually
        # apply shank 1's state (spinboxes, table, sidebar, colour combo).
        self.select_shank(0)

        self._popup_bregma_lambda()

    def update_voxel_spinbox_ranges(self):
        """Keep the bregma/lambda/insert/deepest-point voxel spinboxes'
        limits in sync with whichever volume is currently active -- the
        subject's own MRI here at setup, the atlas once
        Registration.do_get_shank_line swaps self.LoadMRI.volumes[0] to
        it. Without a refresh there, they keep the MRI's (usually
        smaller) shape as their max forever: any atlas voxel coordinate
        beyond that gets silently clamped by Qt when set. insert/deep
        never had their max set at all before this, silently relying on
        whatever default the .ui file's spinboxes happened to have."""
        shape = self.LoadMRI.volumes[0].slices[0].shape  # zyx
        max_x, max_y, max_z = shape[2], shape[1], shape[0]
        for sb in (self.ui.spinBox_tp_bregma_x, self.ui.spinBox_tp_lambda_x,
                   self.ui.spinBox_tp_insert_x, self.ui.spinBox_tp_deep_x):
            sb.setMaximum(max_x)
        for sb in (self.ui.spinBox_tp_bregma_y, self.ui.spinBox_tp_lambda_y,
                   self.ui.spinBox_tp_insert_y, self.ui.spinBox_tp_deep_y):
            sb.setMaximum(max_y)
        for sb in (self.ui.spinBox_tp_bregma_z, self.ui.spinBox_tp_lambda_z,
                   self.ui.spinBox_tp_insert_z, self.ui.spinBox_tp_deep_z):
            sb.setMaximum(max_z)

    @staticmethod
    def _save_view_svg_raster(stacked, path, canvas=None):
        """Export whatever 2D view `stacked` (stackedWidget_axial/coronal/
        sagittal) is currently showing -- MRI reslice, constrained oblique
        or atlas clipped view -- as an SVG wrapping a PNG of its render
        window. VTK's GL2PS vector export comes out black for these, and
        pyvista's screenshot() reads the front buffer (black when the
        widget isn't the visible page, hence the same back-buffer read the
        PDF export uses). Not vector: sharp only at the on-screen size."""
        import base64, io
        import numpy as np
        import vtk
        from PIL import Image
        from vtk.util import numpy_support
        widget = next((w for w in stacked.currentWidget().findChildren(QtWidgets.QWidget)
                       if hasattr(w, 'GetRenderWindow') and w.isVisible()), None)
        if widget is None:
            raise RuntimeError("no visible render widget in the current page")
        from xml.sax.saxutils import escape
        rw = widget.GetRenderWindow()
        rw.Render()

        # The text (angle labels, region names, scale bar, B/L tags, ...) is
        # pulled out of the raster: collect every text actor with its
        # on-screen position, hide it for the screenshot, and write it back
        # below as real SVG <text>. Backgrounds go white, so light text
        # (all of it was white-on-black) is turned dark.
        texts = []   # (string, x_px, y_px_from_bottom, size_px, (r,g,b), bold, hjust, vjust)
        hidden = []
        bg_restore = []
        renderers = rw.GetRenderers()
        renderers.InitTraversal()
        renderer_list = [renderers.GetNextItem() for _ in range(renderers.GetNumberOfItems())]

        def _from_prop(tprop):
            return (tuple(tprop.GetColor()), bool(tprop.GetBold()), int(tprop.GetJustification()),
                    int(tprop.GetVerticalJustification()))

        for ren in renderer_list:
            bg_restore.append((ren, ren.GetBackground(), ren.GetGradientBackground()))
            ren.GradientBackgroundOff()
            ren.SetBackground(1, 1, 1)
            props = ren.GetViewProps()
            props.InitTraversal()
            for _ in range(props.GetNumberOfItems()):
                a = props.GetNextProp()
                if not a.GetVisibility():
                    continue
                if isinstance(a, vtk.vtkCaptionActor2D):
                    ax, ay, _az = a.GetAttachmentPoint()
                    coord = vtk.vtkCoordinate()
                    coord.SetCoordinateSystemToWorld()
                    coord.SetValue(ax, ay, _az)
                    dx, dy = coord.GetComputedDoubleDisplayValue(ren)[:2]
                    tp_ = a.GetCaptionTextProperty()
                    vp = ren.GetSize()
                    size = max(8.0, 0.7 * a.GetHeight() * vp[1])
                    col, bold, _hj, _vj = _from_prop(tp_)
                    texts.append((a.GetCaption(), dx + 3, dy + 3, size, col, bold, 0, 0))
                    hidden.append(a)
                elif isinstance(a, vtk.vtkTextActor):
                    tprop = a.GetTextProperty()
                    x, y = a.GetPositionCoordinate().GetComputedDoubleDisplayValue(ren)[:2]
                    col, bold, hj, vj = _from_prop(tprop)
                    texts.append((a.GetInput(), x, y, float(tprop.GetFontSize()), col, bold, hj, vj))
                    hidden.append(a)
                elif isinstance(a, vtk.vtkBillboardTextActor3D):
                    tprop = a.GetTextProperty()
                    coord = vtk.vtkCoordinate()
                    coord.SetCoordinateSystemToWorld()
                    coord.SetValue(*a.GetPosition())
                    x, y = coord.GetComputedDoubleDisplayValue(ren)[:2]
                    col, bold, hj, vj = _from_prop(tprop)
                    texts.append((a.GetInput(), x, y, float(tprop.GetFontSize()), col, bold, hj, vj))
                    hidden.append(a)
        for a in hidden:
            a.SetVisibility(0)
        try:
            rw.Render()
            w2i = vtk.vtkWindowToImageFilter()
            w2i.SetInput(rw)
            w2i.ReadFrontBufferOff()
            w2i.ShouldRerenderOn()
            w2i.Update()
            vtk_image = w2i.GetOutput()
        finally:
            for a in hidden:
                a.SetVisibility(1)
            for ren, bg, grad in bg_restore:
                ren.SetBackground(*bg)
                ren.SetGradientBackground(grad)
            rw.Render()
        width, height, _ = vtk_image.GetDimensions()
        arr = numpy_support.vtk_to_numpy(vtk_image.GetPointData().GetScalars())
        arr = arr.reshape(height, width, -1)[::-1][:, :, :3]
        img = Image.fromarray(arr.astype(np.uint8))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        w, h = img.size
        cw, ch = canvas if canvas else (w, h)
        scale = min(cw / w, ch / h)
        ox, oy = (cw - w * scale) / 2, (ch - h * scale) / 2

        text_svg = []
        for string, x, y, size, col, bold, hj, vj in texts:
            if not string:
                continue
            lum = 0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]
            if lum > 0.8:
                col = (0, 0, 0)
            rgb = "rgb({},{},{})".format(*[int(round(c * 255)) for c in col])
            anchor = {0: "start", 1: "middle", 2: "end"}.get(hj, "start")
            baseline = {0: "text-after-edge", 1: "central", 2: "text-before-edge"}.get(vj, "text-after-edge")
            lines = str(string).split("\n")
            ypix = h - y
            weight = "bold" if bold else "normal"
            tspans = "".join(
                f'<tspan x="{x:.1f}" dy="{0 if i == 0 else size * 1.2:.1f}">{escape(line)}</tspan>'
                for i, line in enumerate(lines))
            text_svg.append(
                f'<text y="{ypix:.1f}" font-family="Arial, Helvetica, sans-serif" '
                f'font-size="{size:.1f}" font-weight="{weight}" '
                f'fill="{rgb}" text-anchor="{anchor}" dominant-baseline="{baseline}">{tspans}</text>')

        with open(path, "w", encoding="utf-8") as f:
            f.write(
                f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{cw}" height="{ch}" viewBox="0 0 {cw} {ch}">'
                f'<rect width="{cw}" height="{ch}" fill="white"/>'
                f'<g transform="translate({ox:.2f},{oy:.2f}) scale({scale:.5f})">'
                f'<image width="{w}" height="{h}" '
                f'xlink:href="data:image/png;base64,{b64}"/>'
                + "".join(text_svg) +
                f'</g></svg>')

    @staticmethod
    def _force_svg_canvas(path, cw, ch):
        """Re-wrap an existing SVG (the GL2PS 3D export) in a cw x ch canvas,
        scaled to fit and centred, so it matches the other exported views."""
        import re
        txt = open(path, encoding="utf-8").read()
        m = re.search(r'<svg\b[^>]*>', txt)
        if not m:
            return
        tag = m.group(0)
        wm = re.search(r'\bwidth="([\d.]+)', tag)
        hm = re.search(r'\bheight="([\d.]+)', tag)
        if not (wm and hm):
            return
        w, h = float(wm.group(1)), float(hm.group(1))
        inner_tag = re.sub(r'\s(width|height)="[^"]*"', '', tag)
        if 'viewBox' not in inner_tag:
            inner_tag = inner_tag.replace('<svg', f'<svg viewBox="0 0 {w:g} {h:g}"', 1)
        inner_tag = inner_tag.replace(
            '<svg', f'<svg x="0" y="0" width="{cw}" height="{ch}" '
                    f'preserveAspectRatio="xMidYMid meet"', 1)
        body = txt[m.end():].rsplit('</svg>', 1)[0]
        outer = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{cw}" height="{ch}" '
                 f'viewBox="0 0 {cw} {ch}">')
        with open(path, "w", encoding="utf-8") as f:
            f.write(f'{outer}{inner_tag}{body}</svg></svg>')

    def _hide_angle_actors(self):
        """Hide every angle arc/caption (2D views + 3D window); returns an undo fn."""
        hidden = []
        def _hide(a):
            if a is not None and a.GetVisibility():
                a.SetVisibility(False)
                hidden.append(a)
        for d in (getattr(self, 'shank_angle_text_actors', {}),
                  getattr(self, 'shank_angle_arc_actors', {}),
                  getattr(self, 'shank_angle_arc2d_actors', {}),
                  getattr(self, '_oblique_angle_actors', {})):
            for v in d.values():
                for a in (v if isinstance(v, (list, tuple)) else [v]):
                    _hide(a)
        if self.tp3d_window is not None:
            for nm, act in list(self.tp3d_window.plotter.actors.items()):
                if nm in ('angle_legend', 'axis_angle_arc') or nm.startswith('shank_angle'):
                    _hide(act)
        def _undo():
            for a in hidden:
                a.SetVisibility(True)
        return _undo

    def save_all_svg(self):
        """SAVE AS SVG: shank info column, the three 2D views and (if its
        window is open) the 3D view, all into one chosen folder. The 3D view goes through VTK's GL2PS; the 2D views save whatever page is
        currently showing as an embedded render (_save_view_svg_raster)."""
        folder = QtWidgets.QFileDialog.getExistingDirectory(
            self.MW, "Choose folder for SVG export")
        if not folder:
            return
        saved, failed = [], []

        # all four views (3 x 2D + 3D) share one square canvas: the largest
        # on-screen render widget side among them
        def _widget_size(stacked):
            wd = next((w for w in stacked.currentWidget().findChildren(QtWidgets.QWidget)
                       if hasattr(w, 'GetRenderWindow') and w.isVisible()), None)
            return (wd.width(), wd.height()) if wd is not None else (0, 0)
        sizes = [_widget_size(st) for st in (self.ui.stackedWidget_coronal,
                                             self.ui.stackedWidget_sagittal,
                                             self.ui.stackedWidget_axial)]
        if self.tp3d_window is not None:
            sizes.append((self.tp3d_window.plotter.interactor.width(),
                          self.tp3d_window.plotter.interactor.height()))
        side = max([max(s_) for s_ in sizes] + [1])
        canvas = (side, side)
        undo_angles = self._hide_angle_actors()
        try:
            self._save_all_svg_files(folder, canvas, saved, failed)
        finally:
            undo_angles()
            if self.tp3d_window is not None:
                self.tp3d_window.plotter.render()
        msg = "Saved: " + ", ".join(saved)
        if failed:
            msg += "\nFailed:\n" + "\n".join(failed)
        QtWidgets.QMessageBox.information(self.MW, "SVG export", msg)

    def _save_all_svg_files(self, folder, canvas, saved, failed):
        def _try(name, fn):
            path = os.path.join(folder, name)
            try:
                fn(path)
                saved.append(name)
            except Exception as e:
                failed.append(f"{name}: {e}")

        _try("shank_info.svg", self.shank_sidebar.save_svg)
        for name, stacked in (("coronal.svg", self.ui.stackedWidget_coronal),
                              ("sagittal.svg", self.ui.stackedWidget_sagittal),
                              ("axial.svg", self.ui.stackedWidget_axial)):
            _try(name, lambda p, st=stacked: self._save_view_svg_raster(st, p, canvas))
        def _skull(path):
            from trajectory_planning.file_input_output import FileOutput
            FileOutput(self.MW, self.MW.data_pre_resampled,
                       parent=self.MW).save_skull_reference_svg(path)
        _try("skull_reference.svg", _skull)
        if self.tp3d_window is not None:
            def _svg3d(path):
                self.tp3d_window.save_svg(path)
                self._force_svg_canvas(path, *canvas)
            _try("trajectory_3d.svg", _svg3d)

    def _open_traj_from_coords(self):
        """Back-tracing dialog: bregma-relative insertion point + angle ->
        shank placement, regions, Excel export."""
        from trajectory_planning.trajectory_from_coords import TrajectoryFromCoordsDialog
        if self.coords_bregma is None or self.coords_lambda is None:
            QtWidgets.QMessageBox.information(
                self.MW, self.ref_text("Bregma/lambda needed"),
                self.ref_text("Set bregma and lambda first -- coordinates are relative to them."))
            return
        # one dialog per shank selection: its title/target is the current shank
        if self._traj_from_coords_dlg is not None:
            self._traj_from_coords_dlg.close()
        self._traj_from_coords_dlg = TrajectoryFromCoordsDialog(self, self.MW)
        from gui_utils import reference_labels
        reference_labels.relabel(self._traj_from_coords_dlg, self.ref_names())
        self._traj_from_coords_dlg.show()

    def open_3d_window(self):
        """Opens (or resurfaces) the standalone 3D atlas/shank view -- kept as a
        single persistent instance so its region/shank visibility stays put
        between opens. It's a QDockWidget added to MW once, appended into
        MW's own dock area (not floating) the first time, so it starts
        docked alongside the main window rather than as a separate floating
        window -- the user can still drag it out to float it afterwards."""
        # The 3D view itself is in the main window's 2x2 grid
        # (trajectory_planning_3d/embed.py); this dock holds its options.
        from trajectory_planning_3d import embed
        if embed.try_embed(self.MW) is None:
            return  # Bregma/Lambda/atlas overlay not there yet
        if not getattr(self.tp3d_window, '_docked', False):
            self.tp3d_window._docked = True
            self.MW.addDockWidget(Qt.RightDockWidgetArea, self.tp3d_window)
            # addDockWidget alone can leave it docked but squeezed to near
            # nothing if MW's central widget claims all the space
            self.MW.resizeDocks([self.tp3d_window], [320], Qt.Horizontal)
        self.tp3d_window.show()
        self.tp3d_window.raise_()
        self.tp3d_window.activateWindow()

    def ref_names(self):
        """Display names of the chosen atlas's two reference points:
        ('Bregma', 'Lambda'), or e.g. ('EBZ', 'AP ref') for the macaque
        atlas (mrid_utils/atlas_registry.py)."""
        from mrid_utils.atlas_registry import ATLASES, DEFAULT_ATLAS, reference_names
        return reference_names(ATLASES[getattr(self, 'active_atlas_id', DEFAULT_ATLAS)])

    def ref_text(self, text):
        """text with Bregma/Lambda replaced by this atlas's own names."""
        from gui_utils.reference_labels import substitute
        return substitute(text, self.ref_names())

    def show_step_popup(self, title, steps):
        title = self.ref_text(title)
        steps = [self.ref_text(s) for s in steps]
        # modeless: loading carries on behind it (gui_utils/step_popup.py)
        step_popup.show(self.MW, title, steps)

    def show_current_step_popup(self):
        """pushButton_questionmark: show whichever step's instructions are
        actually relevant right now, based on live state -- NOT whatever
        popup happened to fire last (that goes stale the moment the user
        moves to a different step/shank than when it was shown)."""
        if self.ui.stackedWidget_trajectoryplanning.currentIndex() == 0:
            if self.ui.pushButton_paint_done.isVisible():
                self._popup_red_areas()
            else:
                self._popup_bregma_lambda()
        elif (self.shank_geometry_mode == "custom"
                and self.ui.stackedWidget_dfx.currentIndex() == 1):
            self._popup_geometry()
        else:
            self._popup_insertion()

    def _popup_bregma_lambda(self):
        self.show_step_popup(
            "Step 1: Bregma and Lambda",
            ["Move the cursor onto Bregma in the MRI views, then click "
             "'Save Cursor Position as Bregma'.",
             "Move the cursor onto Lambda in the MRI views, then click "
             "'Save Cursor Position as Lambda'.",
             "Then click 'Next' to continue."])

    def _popup_red_areas(self):
        self.show_step_popup(
            "Mark Regions to Avoid",
            ["Use the paintbrush to mark, in red, any regions the shank(s) must avoid.",
             "Click 'Continue with Trajectory Planning' when done."])


    def _popup_geometry(self):
        self.show_step_popup(
            "Step 2: Define Shank Geometry",
            ["Click 'Please load dxf File' to select this shank's DXF drawing.",
             "Click 'Run bending model' to bend it into the probe geometry.",
             "Click 'Add current run as shank' to commit it to this shank.",
             "Repeat for every shank (switch shanks with the dropdown above)."])

    def _popup_insertion(self):
        self.show_step_popup(
            "Step 2: Insertion and Deepest Point",
            ["Move the cursor to where the shank enters the brain, then click "
             "'Save Edge Point vertically above Cursor Position as Insert-Point'.",
             "Move the cursor to the shank's deepest point, then click "
             "'Save Cursor Position as Deepest-Point'."])

    def show_geometry_step_popup(self):
        """Auto-triggered once, right when the custom (DXF) geometry panel
        first opens -- the insertion/deepest-point popup is deliberately
        held back until this is done for every shank (see
        show_insertion_step_popup). Adding a shank later re-arms this so a
        shank added after the initial batch still gets a reminder."""
        if self._geometry_popup_shown:
            return
        self._geometry_popup_shown = True
        self._popup_geometry()

    def show_insertion_step_popup(self):
        """Auto-triggered: for 'predefined' geometry this is shown as soon
        as the insertion/deepest-point page appears. For 'custom' (DXF)
        geometry it's held back until every shank has geometry plotted --
        placing insertion/deepest points before that is premature, since
        the user still has to load/bend the DXF geometry for each shank
        first. Adding a shank later re-arms this (see add_shank)."""
        if self._insertion_popup_shown:
            return
        self._insertion_popup_shown = True
        self._popup_insertion()
