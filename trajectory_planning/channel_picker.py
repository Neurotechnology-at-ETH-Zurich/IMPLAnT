# This Python file uses the following encoding: utf-8
"""Which recording channel goes on which DXF contact (Shank Geometry panel).

A channel list (typed, default-numbered, or taken from a Neuroscope XML) is
assigned to a shank's contacts in reading order: by depth after bending,
shallowest first (as Neuroscope lists a group), and left to right for
contacts side by side at the same depth. "List starts at the tip" reverses
the depth order.

A Neuroscope XML often covers more than one probe (several DXF designs, or
a 128-channel headstage on two 64-channel arrays). The picker takes a window
of the DXF's contact count out of one XML group, or out of all groups in
order, starting at a chosen position.

The pure functions here hold the rules; install() adds the controls under
pushButton_xml; dfx_geometry.DfxGeometry wires them.
"""
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QScrollArea,
                               QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

SAME_DEPTH_UM = 2.0       # contacts closer than this in depth count as side by side
MAX_LABELS = 512          # beyond this the overview gets unreadable: no labels


# ------------------------------------------------------------------ rules --
def contact_order(xy, bottom_to_top=False, same_depth_um=SAME_DEPTH_UM):
    """Row indices of `xy` (N×2, x right, y up) in the order channels are
    assigned: by depth (top first, or bottom first), then left to right."""
    xy = np.asarray(xy, dtype=float)
    if xy.size == 0:
        return np.zeros(0, dtype=int)
    y = xy[:, 1]
    # depth bands: walk the sorted depths, start a new band at each gap
    sorted_y = np.sort(y)[::-1]
    band_of = {}
    band, prev = 0, None
    for v in sorted_y:
        if prev is not None and prev - v > same_depth_um:
            band += 1
        band_of.setdefault(v, band)
        prev = v
    bands = np.array([band_of[v] for v in y])
    if bottom_to_top:
        bands = -bands
    return np.lexsort((xy[:, 0], bands))


def assign(channels, order):
    """Per-row channel IDs: the k-th listed channel goes to row order[k]."""
    channels = np.asarray(channels).ravel()
    out = np.empty(len(order), dtype=channels.dtype if channels.size else int)
    out[np.asarray(order)] = channels
    return out


def xml_sources(groups):
    """(label, channels) per XML group, plus all groups in order."""
    out = []
    for i, g in enumerate(groups):
        g = np.asarray(g).ravel()
        preview = " ".join(str(int(c)) for c in g[:4]) + (" …" if g.size > 4 else "")
        out.append((f"Group {i + 1}: {g.size} ch ({preview})", g))
    if len(groups) > 1:
        allc = np.concatenate([np.asarray(g).ravel() for g in groups])
        out.append((f"All groups in order: {allc.size} ch", allc))
    return out


def window(channels, start, n):
    """n consecutive channels from position `start` (0-based); fewer if the
    list runs out (the caller reports the mismatch)."""
    channels = np.asarray(channels).ravel()
    if n is None:
        return channels[start:]
    return channels[start:start + n]


# --------------------------------------------------------------- controls --
def install(ui):
    """XML window picker under pushButton_xml, plus the order / label
    options (once per ui build)."""
    if getattr(ui, 'comboBox_xml_group', None) is not None:
        return
    button = ui.pushButton_xml
    grid = button.parentWidget().layout()
    index = grid.indexOf(button)
    cell = grid.getItemPosition(index) if index >= 0 else (10, 0, 1, 3)
    holder = QWidget(button.parentWidget())
    holder.setObjectName('widget_xml_channels')
    v = QVBoxLayout(holder)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    grid.removeWidget(button)
    button.setParent(holder)
    v.addWidget(button)

    options = QWidget(holder)
    options.setObjectName('widget_channel_options')
    ov = QVBoxLayout(options)
    ov.setContentsMargins(0, 0, 0, 0)
    ov.setSpacing(4)

    xml_row = QWidget(options)
    xml_row.setObjectName('widget_xml_window')
    xr = QHBoxLayout(xml_row)
    xr.setContentsMargins(0, 0, 0, 0)
    combo = QComboBox(xml_row)
    combo.setObjectName('comboBox_xml_group')
    combo.setToolTip("Which part of the XML this DXF design is wired to: one channel group, "
                     "or all groups one after the other.")
    start = QSpinBox(xml_row)
    start.setObjectName('spinBox_xml_start')
    start.setMinimum(1)
    start.setToolTip("Position in that list of this design's first channel: the design takes "
                     "as many consecutive channels as it has contacts, starting here.")
    xr.addWidget(QLabel("XML channels", xml_row))
    xr.addWidget(combo, 1)
    xr.addWidget(QLabel("from #", xml_row))
    xr.addWidget(start)
    xml_row.setVisible(False)          # until an XML is loaded
    ov.addWidget(xml_row)

    order_row = QHBoxLayout()
    reverse = QCheckBox("List starts at the tip", options)
    reverse.setObjectName('checkBox_channels_bottom_up')
    reverse.setToolTip("Off: the first channel goes on the shallowest contact (Neuroscope's "
                       "top-to-bottom order). On: on the deepest one, at the tip. Depth is "
                       "where each contact ends up after bending; contacts side by side are "
                       "taken left to right either way. Applies when you add the run as a shank.")
    labels = QCheckBox("Show channel IDs", options)
    labels.setObjectName('checkBox_channel_labels')
    labels.setChecked(True)
    labels.setToolTip("Write each contact's channel ID next to it in the plot, to check the "
                      "wiring against your connector map.")
    order_row.addWidget(reverse)
    order_row.addWidget(labels)
    order_row.addStretch(1)
    ov.addLayout(order_row)
    v.addWidget(options)

    grid.addWidget(holder, *cell)
    # the grid row is sized for the button alone: reserve the rows' height
    xml_row.setMinimumHeight(ROW_HEIGHT)
    holder.setSizePolicy(holder.sizePolicy().horizontalPolicy(), QSizePolicy.Fixed)
    ui.widget_xml_channels = holder
    ui.comboBox_xml_group = combo
    ui.spinBox_xml_start = start
    ui.widget_xml_window = xml_row
    ui.widget_channel_options = options
    ui.checkBox_channels_bottom_up = reverse
    ui.checkBox_channel_labels = labels
    show_xml_window(ui, False)
    _scroll_when_short(button.parentWidget().parentWidget()
                       if holder.parentWidget() is None else holder.parentWidget())


ROW_HEIGHT = 30


def _scroll_when_short(box):
    """Put the controls' group box in a scroll area: with the extra rows its
    controls no longer fit a short window, and a squeezed grid lays them
    on top of each other instead of shrinking them."""
    parent = box.parentWidget()
    layout = parent.layout() if parent is not None else None
    if layout is None or isinstance(parent.parentWidget(), QScrollArea):
        return
    scroll = QScrollArea(parent)
    scroll.setObjectName(f'scroll_{box.objectName()}')
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setStyleSheet('QScrollArea { background: transparent; }')
    scroll.viewport().setAutoFillBackground(False)
    if layout.replaceWidget(box, scroll) is None:
        scroll.deleteLater()
        return
    scroll.setWidget(box)


def show_xml_window(ui, on):
    """Show/hide the XML window row, resizing the holder (its grid row is
    sized for the button alone)."""
    ui.widget_xml_window.setVisible(on)
    holder = ui.widget_xml_channels
    spacing = holder.layout().spacing()
    rows = 2 if on else 1
    holder.setFixedHeight(ui.pushButton_xml.minimumHeight() + rows * (ROW_HEIGHT + spacing) + spacing)
