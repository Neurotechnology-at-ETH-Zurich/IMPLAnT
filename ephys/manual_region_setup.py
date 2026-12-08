# This Python file uses the following encoding: utf-8
"""Fallback for ephys sessions with no MRI-based electrode localization (no
analysed/ folder yet): let the user manually assign each shank's channels to
brain regions instead of running the MRI registration pipeline, so
channel-region coloring, the anat-region combobox and the 3D tag view keep
working.

Each shank can be split into one or more contiguous channel "segments" (e.g.
"first 12 channels: CA1, remaining 20: cortex"), matching how a real
electrode actually passes through more than one region along its length.
Atlas x/y/z are written as placeholders (0,0,0) -- there is no per-channel 3D
registration behind a manual tag, and everything downstream
(ephys/mrid_info.py, ephys/visualisation3D.py, ephys/change_anatRegion.py)
reads analysed/<tag>/channel_atlas_coordinates.xlsx exactly like it would for
a real MRI-localized shank, so none of that code needed to change.
"""
import os

import nibabel as nib
import numpy as np
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QCompleter, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget
)

from paths_config import _paths
from mrid_utils import handlers

UNKNOWN_REGION = "Unknown"
UNKNOWN_ATLAS_IDX = 0   # "Clear Label" / background in every itk-snap atlas label file


def analysed_dir_missing(session_path):
    """True if this session has no analysed/ folder at all, or an empty one --
    i.e. no MRI-based electrode localization (real or manually-tagged) has
    been produced for it yet."""
    analysed = os.path.join(session_path, "analysed")
    return not (os.path.isdir(analysed) and any(f.is_dir() for f in os.scandir(analysed)))


def _present_atlas_indices():
    """IDX values that actually have at least one voxel in the reference atlas
    volume. Some .label file entries are reserved/unused legend colors with no
    painted voxels anywhere -- picking one of those crashes the 3D
    atlas-region highlight in visualisation3D.py's manually_pick_point (its
    threshold() finds zero matching cells), so those are kept out of the
    manual-entry region list entirely."""
    volume_path = os.path.join(_paths['atlas_folder'], _paths['atlas_volume'])
    data = nib.load(volume_path).get_fdata()
    return set(np.unique(np.round(data).astype(int)).tolist())


def load_region_labels():
    """The same atlas label file every other region picker in the app reads
    (ephys/visualisation3D.py's load_labels(), trajectory_planning_3d's
    AddRegionDialog) -- guaranteed present by the ensure_atlas_available()
    check main_window.py already runs before any ephys data is opened.
    Filtered down to labels that actually appear in the atlas volume (see
    _present_atlas_indices)."""
    labels_path = os.path.join(_paths['atlas_folder'], _paths['atlas_labels'])
    labels_df = handlers.read_itk_snap_labels(labels_path)
    present = _present_atlas_indices()
    return labels_df[labels_df['IDX'].isin(present)].reset_index(drop=True)


class ShankSegmentEditor(QWidget):
    """One shank's channel-range -> region assignment: a stack of
    (channel count, region name) rows that together cover up to
    total_channels, in probe order from the insertion point (dorsal/shallow,
    channel index 0, first row) down to the probe tip (ventral/deepest, last
    channel). Left unedited, the shank is entirely "Unknown"; add a single
    row covering all channels for a uniform tag, or several rows to split
    the shank into anatomically distinct ranges.

    Below that, individual channels (picked by their real channel number, not
    by counting from the insertion point) can be given their own region
    directly -- these overrides are applied on top of the ranges above, so a
    single odd channel doesn't force splitting a range around it."""

    def __init__(self, channels, region_names, initial_regions=None, parent=None):
        super().__init__(parent)
        self.channels = list(channels)
        self.total_channels = len(self.channels)
        self.region_names = region_names
        self._rows = []        # [(count_spin, region_edit, row_widget), ...]
        self._overrides = {}   # channel_id -> (region_text, row_widget)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(QLabel("↑ insertion point (dorsal / shallow)"))
        self.rows_layout = QVBoxLayout()
        outer.addLayout(self.rows_layout)
        outer.addWidget(QLabel("↓ probe tip (ventral / deepest)"))

        bottom = QHBoxLayout()
        self.remaining_label = QLabel()
        self.add_btn = QPushButton("+ Add region segment")
        self.add_btn.clicked.connect(lambda: self._add_row())
        bottom.addWidget(self.remaining_label)
        bottom.addStretch()
        bottom.addWidget(self.add_btn)
        outer.addLayout(bottom)

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        outer.addWidget(divider)
        outer.addWidget(QLabel("Or set one specific channel's region directly:"))

        override_row = QHBoxLayout()
        self.channel_combo = QComboBox()
        self.channel_combo.addItems([str(c) for c in self.channels])
        self.override_region_edit = QLineEdit()
        self.override_region_edit.setPlaceholderText("Region for this channel...")
        override_completer = QCompleter(self.region_names, self.override_region_edit)
        override_completer.setCaseSensitivity(Qt.CaseInsensitive)
        override_completer.setFilterMode(Qt.MatchContains)
        self.override_region_edit.setCompleter(override_completer)
        set_btn = QPushButton("Set")
        set_btn.clicked.connect(self._add_override_from_inputs)
        override_row.addWidget(QLabel("Channel:"))
        override_row.addWidget(self.channel_combo)
        override_row.addWidget(self.override_region_edit, 1)
        override_row.addWidget(set_btn)
        outer.addLayout(override_row)

        self.overrides_layout = QVBoxLayout()
        outer.addLayout(self.overrides_layout)

        if initial_regions:
            self._populate(initial_regions)
        self._update_remaining()

    def _add_override_from_inputs(self):
        text = self.override_region_edit.text().strip()
        if not text:
            return
        channel_id = self.channels[self.channel_combo.currentIndex()]
        self._add_override_row(channel_id, text)
        self.override_region_edit.clear()

    def _add_override_row(self, channel_id, region_text):
        existing = self._overrides.get(channel_id)
        if existing is not None:
            existing[1].setParent(None)
            existing[1].deleteLater()

        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel(f"Channel {channel_id} → {region_text}"), 1)
        remove_btn = QPushButton("Remove")
        remove_btn.clicked.connect(lambda: self._remove_override(channel_id))
        row.addWidget(remove_btn)
        self.overrides_layout.addWidget(row_widget)

        self._overrides[channel_id] = (region_text, row_widget)

    def _remove_override(self, channel_id):
        entry = self._overrides.pop(channel_id, None)
        if entry is None:
            return
        _, row_widget = entry
        self.overrides_layout.removeWidget(row_widget)
        row_widget.setParent(None)
        row_widget.deleteLater()

    def overrides(self):
        """[(channel_id, region_text), ...] set via the single-channel picker,
        exactly as currently entered (validated by the dialog at Save time)."""
        return [(channel_id, text) for channel_id, (text, _) in self._overrides.items()]

    def _populate(self, initial_regions):
        """Pre-fill from an existing per-channel region list (e.g. re-editing
        a previously manually-tagged shank), collapsing consecutive identical
        regions into one segment each -- including 'Unknown' runs, so the
        channel-order alignment stays exact even if 'Unknown' isn't only at
        the end."""
        runs = []
        for name in initial_regions:
            if runs and runs[-1][1] == name:
                runs[-1][0] += 1
            else:
                runs.append([1, name])
        for count, name in runs:
            self._add_row(count=count, region_text=name)

    def _assigned(self):
        return sum(spin.value() for spin, _, _ in self._rows)

    def _remaining(self):
        return self.total_channels - self._assigned()

    def _update_remaining(self):
        remaining = self._remaining()
        self.remaining_label.setText(
            f"{self._assigned()} / {self.total_channels} channels assigned"
            + (f" ({remaining} left → tagged 'Unknown')" if remaining > 0 else ""))
        self.add_btn.setEnabled(remaining > 0)
        # each row's own max = total minus every OTHER row's count, so rows
        # can never sum past total_channels
        for spin, _, _ in self._rows:
            spin.blockSignals(True)
            spin.setMaximum(spin.value() + remaining)
            spin.blockSignals(False)

    def _add_row(self, count=None, region_text=""):
        remaining = self._remaining()
        if remaining <= 0:
            return
        if count is None:
            count = remaining   # default: use up the rest of the shank

        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)

        count_spin = QSpinBox()
        count_spin.setRange(1, remaining)
        count_spin.setValue(count)
        count_spin.setSuffix(" channels")

        region_edit = QLineEdit()
        region_edit.setPlaceholderText("Start typing a region name...")
        region_edit.setText(region_text)
        completer = QCompleter(self.region_names, region_edit)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        region_edit.setCompleter(completer)

        remove_btn = QPushButton("Remove")

        row.addWidget(count_spin)
        row.addWidget(region_edit, 1)
        row.addWidget(remove_btn)
        self.rows_layout.addWidget(row_widget)

        entry = (count_spin, region_edit, row_widget)
        self._rows.append(entry)

        count_spin.valueChanged.connect(self._update_remaining)
        remove_btn.clicked.connect(lambda: self._remove_row(entry))

        self._update_remaining()

    def _remove_row(self, entry):
        self._rows.remove(entry)
        self.rows_layout.removeWidget(entry[2])
        entry[2].setParent(None)
        entry[2].deleteLater()
        self._update_remaining()

    def segments(self):
        """[(channel_count, region_text), ...] in shank-channel order, exactly
        as currently entered (region_text may be blank or not resolve to a
        real region yet -- the dialog validates that at Save time)."""
        return [(spin.value(), edit.text().strip()) for spin, edit, _ in self._rows]


class ManualShankRegionDialog(QDialog):
    """One ShankSegmentEditor per shank. "Skip" (and closing the dialog
    without saving) tags every channel on every shank "Unknown" instead of
    blocking the ephys view."""

    def __init__(self, shank_channel_lists, region_df, initial_assignments=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Set up shanks (no MRI localization found)")
        self.resize(560, 480)
        self.shank_channel_lists = shank_channel_lists
        self._region_names = sorted(region_df[region_df['IDX'] != UNKNOWN_ATLAS_IDX]['LABEL'].tolist())
        self._editors = []
        self._accepted_regions = None
        initial_assignments = initial_assignments or {}

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "No MRI-based electrode localization was found for this session.\n"
            "For each shank, split its channels into one or more brain-region\n"
            "segments (e.g. the first 12 channels in one region, the rest in\n"
            "another) -- channels are listed from the insertion point down to\n"
            "the probe tip. You can also set an individual channel's region\n"
            "directly by its channel number, without counting from the top.\n"
            "This is not a real 3D registration, just labels for channel\n"
            "coloring/grouping. Any channels you leave unassigned are tagged\n"
            "'Unknown'. You can redo this later with the real MRI-based\n"
            "localization workflow."
        ))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        rows_widget = QWidget()
        outer = QVBoxLayout(rows_widget)
        for i, channels in enumerate(shank_channel_lists):
            outer.addWidget(QLabel(f"<b>Shank {i}</b> ({len(channels)} channels)"))
            editor = ShankSegmentEditor(
                channels, self._region_names, initial_regions=initial_assignments.get(i))
            self._editors.append(editor)
            outer.addWidget(editor)
        outer.addStretch()
        scroll.setWidget(rows_widget)
        layout.addWidget(scroll)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok)
        buttons.button(QDialogButtonBox.Ok).setText("Save regions")
        skip_btn = buttons.addButton("Skip (tag as Unknown)", QDialogButtonBox.ActionRole)
        buttons.accepted.connect(self._on_accept)
        skip_btn.clicked.connect(self._on_skip)
        layout.addWidget(buttons)

    def _resolve(self, text):
        if not text or text.lower() == UNKNOWN_REGION.lower():
            return UNKNOWN_REGION
        matches = [n for n in self._region_names if n.lower() == text.lower()]
        return matches[0] if matches else None

    def _on_accept(self):
        per_shank_channel_regions = {}
        for shank_idx, (channels, editor) in enumerate(zip(self.shank_channel_lists, self._editors)):
            total = len(channels)
            regions = []
            for count, text in editor.segments():
                resolved = self._resolve(text)
                if resolved is None:
                    QMessageBox.warning(
                        self, "Unknown region",
                        f'"{text}" (shank {shank_idx}) is not a known atlas region.')
                    return
                regions.extend([resolved] * count)
            # leftover, unassigned trailing channels default to Unknown
            regions.extend([UNKNOWN_REGION] * (total - len(regions)))

            for channel_id, text in editor.overrides():
                resolved = self._resolve(text)
                if resolved is None:
                    QMessageBox.warning(
                        self, "Unknown region",
                        f'"{text}" (channel {channel_id}, shank {shank_idx}) is not a known atlas region.')
                    return
                regions[channels.index(channel_id)] = resolved

            per_shank_channel_regions[shank_idx] = regions
        self._accepted_regions = per_shank_channel_regions
        self.accept()

    def _on_skip(self):
        self._accepted_regions = {
            i: [UNKNOWN_REGION] * len(channels)
            for i, channels in enumerate(self.shank_channel_lists)
        }
        self.accept()

    def region_assignments(self):
        """{shank_index: [region_name_per_channel, ...]}, or None if the
        dialog was dismissed (closed/escaped) without Save or Skip clicked."""
        return self._accepted_regions


def write_manual_analysed_folder(session_path, shank_channel_lists, region_assignments, region_df):
    """Write analysed/shank_XX/channel_atlas_coordinates.xlsx for every shank,
    tagging each channel with its manually-assigned region.
    region_assignments: {shank_index: [region_name_per_channel, ...]}.

    No gaussian_centers_3D.npy is written for these tags -- there is no
    bead-based 3D position behind a manual tag, and MRIDInfo.get_mrid_tag
    (ephys/mrid_info.py) falls back to name order when it's absent, which is
    why tags are zero-padded here.
    """
    analysed = os.path.join(session_path, "analysed")
    os.makedirs(analysed, exist_ok=True)

    for shank_idx, channels in enumerate(shank_channel_lists):
        channel_regions = region_assignments[shank_idx]

        tag_dir = os.path.join(analysed, f"shank_{shank_idx:02d}")
        os.makedirs(tag_dir, exist_ok=True)

        rows = []
        for i, region_name in enumerate(channel_regions):
            if region_name == UNKNOWN_REGION:
                atlas_idx = UNKNOWN_ATLAS_IDX
            else:
                atlas_idx = int(region_df.loc[region_df['LABEL'] == region_name, 'IDX'].iloc[0])
            rows.append({
                "Channel ID": i,
                "Channel": atlas_idx,
                "Channel Label": region_name,
                "Atlas x": 0,
                "Atlas y": 0,
                "Atlas z": 0,
            })
        pd.DataFrame(rows).to_excel(
            os.path.join(tag_dir, "channel_atlas_coordinates.xlsx"), index=False)
