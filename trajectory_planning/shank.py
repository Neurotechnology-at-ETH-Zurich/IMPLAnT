# This Python file uses the following encoding: utf-8
import numpy as np
from PySide6.QtGui import QPixmap, QIcon, QColor

NEON_COLORS = [
    ("Neon Green",  (0,   255,  28), (0.0,        1.0,  28/255)),
    ("Neon Pink",   (255,  20, 147), (1.0,   20/255, 147/255)),
    ("Neon Blue",   (0,   191, 255), (0.0,  191/255,     1.0)),
    ("Neon Yellow", (255, 255,   0), (1.0,        1.0,     0.0)),
    ("Neon Purple",   (138,  0, 196), (138/255, 0.0, 196/255)),
    ("Neon Orange",   (255,  92, 0), (1.0,   92/255, 0.0)),
    ("White",       (255, 255, 255), (1.0,        1.0,     1.0)),
]

def _make_color_icon(color_idx, size=14):
    r, g, b = NEON_COLORS[color_idx][1]
    px = QPixmap(size, size)
    px.fill(QColor(r, g, b))
    return QIcon(px)


class ShankRendering:
    def add_shank(self):
        n = self.ui.comboBox_Shanks.count()
        self.shank_number = n
        # Cycle through the 5 available colours as shanks are added, so
        # e.g. shanks 1, 6, 11, ... share colour 0, shanks 2, 7, 12, ...
        # share colour 1, etc.
        color_idx = n % len(NEON_COLORS)
        self.shank_colors[n] = color_idx
        self.line_actor[n] = {}
        self.label_actor[n] = {}
        self.channel_points[n] = []
        for combo in (self.ui.comboBox_Shanks, self.ui.comboBox_geometry_shanks, self.ui.comboBox_insertion_shank):
            combo.addItem(f"Shank {n+1}")
            combo.setItemData(n, n)
            combo.setItemIcon(n, _make_color_icon(color_idx))
        self.ui.comboBox_Shanks.setCurrentIndex(n)  # triggers select_shank, which syncs comboBox_geometry_shanks
        self.point_actor_deep[n] = {}
        self.point_actor_insert[n] = {}
        self.mri_deep[n] = None
        self.mri_insert[n] = None
        self.coords_deepest_point[n] = None
        self.coords_insert_point[n] = None
        self.direction_atlas[n] = None
        self.atlas_shank_end[n] = None
        self.shank_constraint[n] = None
        self.reset_shank_gui()

        # Re-arm the one-time popups so they're available again for this new
        # shank instead of staying permanently "used up" -- but don't pop
        # one open immediately, that's an unwanted interruption on every
        # "+ Add Shank" click. The '?' button (show_current_step_popup) and
        # the DXF panel's own entry point still show the right thing on
        # demand once this is reset.
        if self.ui.stackedWidget_trajectoryplanning.currentIndex() == 1:
            self._geometry_popup_shown = False
            self._insertion_popup_shown = False

        if self.tp3d_window is not None:
            self.tp3d_window.refresh_shanks()

    def remove_shank(self):
        if self.ui.comboBox_Shanks.count() <= 1:
            return  # always keep at least one
        shank_idx = self.shank_number
        for view_name in ('axial', 'sagittal', 'coronal'):
            if view_name in self.line_actor.get(shank_idx, {}):
                for a in self.line_actor[shank_idx][view_name]:
                    self.LoadMRI.renderers[0][view_name].RemoveActor(a)
                self.LoadMRI.renderers[0][view_name].RemoveActor(self.label_actor[shank_idx][view_name])
                self.LoadMRI.vtk_widgets[0][view_name].GetRenderWindow().Render()

        per_shank_dicts = (
            self.line_actor, self.label_actor, self.channel_points, self.dfx_shank_data,
            self.point_actor_deep, self.point_actor_insert, self.mri_deep, self.mri_insert,
            self.coords_deepest_point, self.coords_insert_point, self.direction_atlas,
            self.atlas_shank_end, self.shank_colors, self.shank_constraint,
        )
        for d in per_shank_dicts:
            d.pop(shank_idx, None)

        # block signals to avoid select_shank firing mid-cleanup
        current_pos = self.ui.comboBox_Shanks.currentIndex()
        for combo in (self.ui.comboBox_Shanks, self.ui.comboBox_geometry_shanks, self.ui.comboBox_insertion_shank):
            combo.blockSignals(True)
            combo.removeItem(current_pos)
            combo.blockSignals(False)

        # ids are assigned 0..count-1 in creation order (add_shank) and
        # never reused -- removing one leaves a gap, so every higher id
        # shifts down by 1 here to restore "id == combo position", which
        # comboBox_Shanks.currentIndexChanged -> select_shank (and several
        # other spots) rely on. Left unrenumbered, every shank after the
        # removed one keeps its old (now too-high) id while still sitting
        # at a combo position one lower -- selecting it then looks up the
        # per-shank dicts under the wrong key (e.g. check_points_in_slice's
        # KeyError). Combo item order is always ascending by id (add_shank
        # only ever appends), so walking positions in order visits old ids
        # in ascending order too -- each dict slot a shank moves OUT of is
        # therefore always freed before anything moves INTO it.
        for pos in range(self.ui.comboBox_Shanks.count()):
            old_id = self.ui.comboBox_Shanks.itemData(pos)
            new_id = pos
            if old_id == new_id:
                continue
            for combo in (self.ui.comboBox_Shanks, self.ui.comboBox_geometry_shanks, self.ui.comboBox_insertion_shank):
                combo.setItemData(pos, new_id)
                combo.setItemText(pos, f"Shank {new_id + 1}")
            for d in per_shank_dicts:
                if old_id in d:
                    d[new_id] = d.pop(old_id)

        self.shank_number = self.ui.comboBox_Shanks.currentData()
        # removing a shank shifts every higher id down by one (see above),
        # which would otherwise leave stale/mismatched indices in here
        self._insertion_confirmed = set()
        self.select_shank(self.shank_number)

        if self.tp3d_window is not None:
            self.tp3d_window.refresh_shanks()
        from trajectory_planning import plan_state; plan_state.schedule_save(self)  # subject DB autosave



    def select_shank(self, index):
        self.shank_number = index
        # checkBox_constraint_90deg/_coronal are single, shared widgets --
        # they display and drive whichever shank is currently selected,
        # while self.shank_constraint is the actual per-shank memory (see
        # ElecGeometryMri.enforce_constraint_90deg/_coronal). Sync them to
        # this shank's own remembered mode here, blocked so it doesn't
        # re-enter enforce_constraint_90deg*/re-apply a constraint -- this
        # is just a display update, not a new user action. Everything else
        # that reacts to the checkboxes (_refresh_oblique_views_for_insert
        # below, the stacked-widget page reset a few lines down) already
        # runs after this and will pick up the restored state.
        if hasattr(self, 'shank_constraint'):
            mode = self.shank_constraint.get(index)
            self.ui.checkBox_constraint_90deg.blockSignals(True)
            self.ui.checkBox_constraint_90deg_coronal.blockSignals(True)
            self.ui.checkBox_constraint_90deg.setChecked(mode == 'ap')
            self.ui.checkBox_constraint_90deg_coronal.setChecked(mode == 'rl')
            self.ui.checkBox_constraint_90deg.blockSignals(False)
            self.ui.checkBox_constraint_90deg_coronal.blockSignals(False)
        # comboBox_Shanks, comboBox_geometry_shanks and comboBox_insertion_shank
        # always show the same shank; whichever one the user just changed
        # drives, the others follow (blocked so they don't re-enter this method).
        for combo in (self.ui.comboBox_Shanks, self.ui.comboBox_geometry_shanks, self.ui.comboBox_insertion_shank):
            if combo.currentIndex() != index:
                combo.blockSignals(True)
                combo.setCurrentIndex(index)
                combo.blockSignals(False)
        self.ui.comboBox_tpColor.blockSignals(True)
        self.ui.comboBox_tpColor.setCurrentIndex(self.shank_colors.get(index, 0))
        self.ui.comboBox_tpColor.blockSignals(False)
        for shank_idx in self.line_actor:
            is_active = (shank_idx == index)
            color = self.get_shank_vtk_color(shank_idx) if is_active else (0.35, 0.35, 0.35)
            opacity = 1.0 if is_active else 0.4
            for view_name, actors in self.line_actor[shank_idx].items():
                for a in actors:
                    if not getattr(a, 'keep_color', False):   # black electrode-free part
                        a.GetProperty().SetColor(*color)
                    a.GetProperty().SetOpacity(opacity * a.GetProperty().GetOpacity())
                self.label_actor[shank_idx][view_name].GetCaptionTextProperty().SetColor(*color)
                self.LoadMRI.vtk_widgets[0][view_name].GetRenderWindow().Render()

        # update spinboxes
        insert = self.coords_insert_point.get(index)
        deep   = self.coords_deepest_point.get(index)
        for sb in (self.ui.spinBox_tp_insert_x, self.ui.spinBox_tp_insert_y, self.ui.spinBox_tp_insert_z,
                   self.ui.spinBox_tp_deep_x,   self.ui.spinBox_tp_deep_y,   self.ui.spinBox_tp_deep_z):
            sb.blockSignals(True)
        if insert is not None:
            self.set_value(list(insert), self.ui.spinBox_tp_insert_x, self.ui.spinBox_tp_insert_y, self.ui.spinBox_tp_insert_z)
        else:
            self.ui.spinBox_tp_insert_x.setValue(0)
            self.ui.spinBox_tp_insert_y.setValue(0)
            self.ui.spinBox_tp_insert_z.setValue(0)
        if deep is not None:
            self.set_value(list(deep), self.ui.spinBox_tp_deep_x, self.ui.spinBox_tp_deep_y, self.ui.spinBox_tp_deep_z)
        else:
            self.ui.spinBox_tp_deep_x.setValue(0)
            self.ui.spinBox_tp_deep_y.setValue(0)
            self.ui.spinBox_tp_deep_z.setValue(0)
        for sb in (self.ui.spinBox_tp_insert_x, self.ui.spinBox_tp_insert_y, self.ui.spinBox_tp_insert_z,
                   self.ui.spinBox_tp_deep_x,   self.ui.spinBox_tp_deep_y,   self.ui.spinBox_tp_deep_z):
            sb.blockSignals(False)

        # update distance spinbox -- MUST match calculate_distance's (and
        # the PDF report's compute()) convention: MRI-space mri_insert/
        # mri_deep with the MRI-resampled spacing, not the raw atlas
        # coords_insert_point/coords_deepest_point with atlas spacing.
        # The atlas->MRI registration transform isn't distance-preserving,
        # so those two conventions disagree, and whichever one last wrote
        # to this spinbox is not necessarily the one the PDF report uses --
        # showing a different depth for the same shank in the GUI vs. the
        # exported PDF.
        mri_insert = self.mri_insert.get(index)
        mri_deep = self.mri_deep.get(index)
        dist = 0.0
        if mri_insert is not None and mri_deep is not None:
            spacing = np.array(self.movingImg_resampled.GetSpacing())
            dist = float(np.linalg.norm((np.array(mri_insert) - np.array(mri_deep)) * spacing))
        self.ui.doubleSpinBox_distance_shank.setValue(dist)

        self.refresh_dfx_channel_display()
        if hasattr(self, 'shank_sidebar'):
            self.shank_sidebar.refresh()
        if hasattr(self, 'atlas_bregma_coords'):
            self.update_shank_angle_display()
        if hasattr(self, 'Vis3D'):
            if insert is None or deep is None:
                # this shank has no insert/deepest points yet -- there's no
                # trajectory to clip a 3D view around, so switch any panel
                # currently in 3D mode back to its plain 2D slice view --
                # the real toggle each pushButton_*View/change_view_*
                # already uses (index 0 = 2D for all three; the 3D/clipped
                # page is 1 for sagittal/axial, but 2 for coronal -- see
                # change_view_coronal), not just a layout/column-width
                # change.
                for stacked, btn in (
                    (self.ui.stackedWidget_coronal, self.ui.pushButton_coronalView),
                    (self.ui.stackedWidget_sagittal, self.ui.pushButton_sagittalView),
                    (self.ui.stackedWidget_axial, self.ui.pushButton_axialView),
                ):
                    stacked.setCurrentIndex(0)
                    btn.setChecked(True)
            else:
                self.Vis3D.refresh_clipped_views(index)

        if self.tp3d_window is not None:
            # just the selection/bold-highlight, not a full refresh --
            # switching which shank is selected happens often (e.g.
            # clicking through them to review) and doesn't itself change
            # any shank's geometry, so recomputing compute_shank_regions
            # for every shank here would reintroduce the exact per-click
            # lag that caching it in refresh_shanks was meant to avoid.
            self.tp3d_window._select_shank(index, sync_combo=True, sync_table=True)
            # roll/pitch nudge buttons are locked based on the SELECTED
            # shank's own constraint (see _update_roll_pitch_enabled) -- the
            # checkBox_constraint_90deg*.toggled signals that normally drive
            # this were just blocked above, so refresh it explicitly here.
            self.tp3d_window._update_roll_pitch_enabled()

        # Switching shanks changes which insert point the oblique
        # constraint view(s) should be anchored on -- without this, picking
        # a different shank left the panel showing the PREVIOUS shank's
        # anchor (or reset to the plain 2D page by the insert-is-None
        # branch above), even though the constraint checkbox was still
        # checked. _refresh_oblique_views_for_insert (ElecGeometryMri,
        # electrode_mri.py) already does exactly this re-anchor + re-open
        # -- hasattr-guarded since select_shank is shared with the plain
        # (non-MRI) TrajectoryPlanning, which has no oblique views at all.
        if hasattr(self, '_refresh_oblique_views_for_insert'):
            self._refresh_oblique_views_for_insert(index)

    def get_shank_vtk_color(self, shank_idx):
        return NEON_COLORS[self.shank_colors.get(shank_idx, 0)][2]

    def update_shank_icon(self, shank_number):
        icon = _make_color_icon(self.shank_colors.get(shank_number, 0))
        for i in range(self.ui.comboBox_Shanks.count()):
            if self.ui.comboBox_Shanks.itemData(i) == shank_number:
                self.ui.comboBox_Shanks.setItemIcon(i, icon)
                break

    def change_shank_color(self, color_idx):
        self.shank_colors[self.shank_number] = color_idx
        vtk_color = NEON_COLORS[color_idx][2]
        for view_name, actors in self.line_actor[self.shank_number].items():
            for a in actors:
                if not getattr(a, 'keep_color', False):   # black electrode-free part
                    a.GetProperty().SetColor(*vtk_color)
            self.label_actor[self.shank_number][view_name].GetCaptionTextProperty().SetColor(*vtk_color)
        self.update_shank_icon(self.shank_number)
        self.render()
        from trajectory_planning import plan_state; plan_state.schedule_save(self)  # subject DB autosave
        if hasattr(self, 'Vis3D'):
            self.Vis3D.refresh_clipped_views(self.shank_number)
        # both colour shanks from self.shank_colors at draw time, not
        # continuously -- neither repaints on its own just because the dict
        # changed, so without this they'd keep showing the old colour until
        # something unrelated happened to trigger a redraw.
        if self.dfx_shank_data:
            self.draw_dfx_probe_overview()
        if hasattr(self, 'shank_sidebar'):
            self.shank_sidebar.refresh()
        if self.tp3d_window is not None:
            self.tp3d_window.refresh_shanks()

    def reset_shank_gui(self):
        for sb in (self.ui.spinBox_tp_insert_x, self.ui.spinBox_tp_insert_y, self.ui.spinBox_tp_insert_z,
                   self.ui.spinBox_tp_deep_x,   self.ui.spinBox_tp_deep_y,   self.ui.spinBox_tp_deep_z):
            sb.blockSignals(True)
            sb.setValue(0)
            sb.blockSignals(False)
        self.ui.doubleSpinBox_distance_shank.setValue(0.0)
        if hasattr(self, 'shank_sidebar'):
            self.shank_sidebar.refresh()
