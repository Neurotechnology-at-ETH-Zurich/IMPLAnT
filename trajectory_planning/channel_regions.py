# This Python file uses the following encoding: utf-8
"""'Show Anatomical Regions' toggle for the trajectory-planning shank column.

When on, everything in the column below the shank buttons is hidden and
ChannelRegionsColumn takes its place: the selected shank's atlas regions as
stacked, labelled bands (insertion end at the top, tip at the bottom) with
every electrode drawn on top as a dot. Contacts packed tighter than a dot
are spread sideways in V shapes (v_lanes) so each stays visible.
"""
import numpy as np
from PySide6 import QtWidgets
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen

from trajectory_planning.shank import NEON_COLORS
from trajectory_planning.shank_sidebar import ShankSidebarWidget

SHOW_TEXT = "Show Anatomical Regions"
HIDE_TEXT = "Hide Anatomical Regions"


def channel_regions(tp, shank_idx):
    """[{channel, region, color, label, height_um}] for every channel of
    shank_idx, insertion end first. Empty if the shank isn't placed yet."""
    points = tp.channel_points.get(shank_idx)
    deep = tp.coords_deepest_point.get(shank_idx)
    labels = getattr(tp, 'mri_label_vol', None)
    if points is None or len(points) == 0 or deep is None or labels is None:
        return []
    points = np.asarray(points, dtype=float)
    dfx = getattr(tp, 'dfx_shank_data', {}).get(shank_idx)
    if dfx is not None and len(dfx.get("channels", ())) == len(points):
        channel_ids = [int(c) for c in dfx["channels"]]
    else:
        channel_ids = list(range(len(points)))
    spacing = np.array(tp.movingImg_resampled.GetSpacing())
    heights = np.linalg.norm((points - np.asarray(deep, dtype=float)) * spacing, axis=1) * 1000
    shape = np.array(labels.shape)
    rows = []
    for ch, p, h in zip(channel_ids, points, heights):
        val = int(labels[tuple(np.clip(np.round(p[::-1]).astype(int), 0, shape - 1))])
        lab = tp.tp_labels.get(val)
        if val == 0:
            name, color = "Clear Label", (60, 60, 60)
        elif lab is not None:
            name, color = lab[4], tuple(int(round(c * 255)) for c in lab[:3])
        else:
            name, color = "Outside / unlabeled", (90, 90, 90)
        rows.append({'channel': ch, 'region': name, 'color': color,
                     'label': val, 'height_um': float(h)})
    rows.sort(key=lambda r: (-round(r['height_um'], 3), -r['channel']))
    return rows


def v_lanes(n, gap_px, dot_px, max_lanes):
    """Horizontal lane (offset in dot steps from the centre) for each of n
    contacts sorted by depth, gap_px apart on average. Contacts closer than
    dot_px are spread over L lanes (L odd) in groups of L, each group laid
    out as a V -- wide at its shallow end, closing to the centre -- so no two
    contacts share a lane within L positions of each other."""
    if n == 0:
        return np.zeros(0, dtype=int)
    lanes = 1 if gap_px >= dot_px else int(np.ceil(dot_px / max(gap_px, 1e-9)))
    lanes = max(1, min(lanes, max_lanes))
    if lanes % 2 == 0:
        lanes = lanes + 1 if lanes + 1 <= max_lanes else lanes - 1
    half = (lanes - 1) // 2
    pattern = [o for k in range(half, 0, -1) for o in (-k, k)] + [0]
    return np.array([pattern[i % lanes] for i in range(n)], dtype=int)


class ChannelRegionsColumn(QtWidgets.QWidget):
    """The selected shank's channels as stacked atlas-region bands (same
    bands as the Shank Info column: insertion end at the top, tip at the
    bottom), each labelled with its region, with every electrode drawn as a
    dot on top. Hover a dot for its channel, region and height."""

    HEADER = 0            # the title lives in ChannelRegionsPanel, outside the scroll
    PX_PER_CHANNEL = 5    # natural height per channel; taller than the view -> it scrolls
    DOT_R = 3.0
    MIN_DOT_R = 1.5
    MAX_V = 5             # most lanes a V spreads over
    LABEL_FRACTION = 0.5      # left part of each band holds the region name

    def __init__(self, tp, parent=None):
        super().__init__(parent)
        self.tp = tp
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self._dots = []           # (x, y, r, text) of the last paint, for tooltips

    def natural_height(self):
        points = self.tp.channel_points.get(self.tp.shank_number)
        n = 0 if points is None else len(points)
        return int(n * self.PX_PER_CHANNEL + 2 * (self.DOT_R + 4))

    def refresh(self):
        self.setMinimumHeight(max(200, self.natural_height()))
        if self.isVisible():
            self.update()

    def _channel_ids(self, n):
        dfx = getattr(self.tp, 'dfx_shank_data', {}).get(self.tp.shank_number)
        if dfx is not None and len(dfx.get("channels", ())) == n:
            return [int(c) for c in dfx["channels"]]
        return list(range(n))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        self._dots = []
        w, h = self.width(), self.height()
        tp = self.tp
        shank_idx = tp.shank_number
        sidebar = getattr(tp, 'shank_sidebar', None)
        layout = sidebar.band_layout(shank_idx) if sidebar is not None and hasattr(tp, 'mri_label_vol') else None
        points = tp.channel_points.get(shank_idx)
        n = 0 if points is None else len(points)

        top, bottom = self.HEADER + 2, h - 2
        rect = QRectF(1, top, w - 2, max(bottom - top, 1))

        if layout is None or not layout['regions'] or layout['contact_depths'] is None:
            painter.setPen(QPen(QColor(90, 90, 90)))
            painter.setBrush(QColor(45, 45, 45))
            painter.drawRoundedRect(rect, 3, 3)
            painter.setPen(QColor(170, 170, 170))
            painter.drawText(rect.adjusted(8, 0, -8, 0), Qt.AlignCenter | Qt.TextWordWrap,
                             "Place this shank's insertion and deepest points first.")
            painter.end()
            return

        regions, cuts = layout['regions'], layout['cuts']
        depths = np.asarray(layout['contact_depths'], dtype=float)
        d0, d1 = layout['depth_min'], layout['depth_max']
        pad = self.DOT_R + 2
        span_px = max(rect.height() - 2 * pad, 1)

        def y_for(d):
            return rect.top() + pad + (d - d0) / max(d1 - d0, 1e-9) * span_px

        painter.save()
        painter.setClipRect(rect)
        name_font = QFont(); name_font.setPointSize(10); name_font.setBold(True)
        small_font = QFont(); small_font.setPointSize(8)
        label_w = rect.width() * self.LABEL_FRACTION
        for k, r in enumerate(regions):
            y_top = rect.top() if k == 0 else y_for(cuts[k])
            y_bot = rect.bottom() if k == len(regions) - 1 else y_for(cuts[k + 1])
            band = QRectF(rect.left(), y_top, rect.width(), max(y_bot - y_top, 1))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(*r['color']))
            painter.drawRect(band)
            painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
            painter.drawLine(QPointF(band.left(), band.top()), QPointF(band.right(), band.top()))
            text_rect = QRectF(band.left() + 6, band.top() + 1, label_w - 8, band.height() - 2)
            painter.setPen(ShankSidebarWidget._high_contrast_color(r['color']))
            painter.setFont(name_font)
            name_fm = QFontMetricsF(name_font)
            if band.height() < name_fm.height():
                continue                           # too thin for any label
            name = r['name']
            name_h = name_fm.boundingRect(QRectF(0, 0, text_rect.width(), 1e4),
                                          Qt.TextWordWrap, name).height()
            if name_h > band.height():             # doesn't fit wrapped: one elided line
                name = name_fm.elidedText(name, Qt.ElideRight, text_rect.width())
                name_h = name_fm.height()
            detail_h = QFontMetricsF(small_font).height()
            show_detail = band.height() >= name_h + detail_h
            y0 = band.center().y() - (name_h + (detail_h if show_detail else 0)) / 2
            painter.save()
            painter.setClipRect(band)
            painter.drawText(QRectF(text_rect.left(), y0, text_rect.width(), name_h),
                             Qt.AlignLeft | Qt.TextWordWrap, name)
            if show_detail:
                painter.setFont(small_font)
                painter.drawText(QRectF(text_rect.left(), y0 + name_h, text_rect.width(), detail_h),
                                 Qt.AlignLeft, f"{r['count']} ch · {r['span_mm']:.2f} mm")
            painter.restore()

        # electrodes: V-spread in the right part of the column
        order = np.argsort(depths, kind='stable')
        ys = np.array([y_for(d) for d in depths])
        lane_area = rect.width() - label_w - 6
        gap = (ys.max() - ys.min()) / max(len(ys) - 1, 1)
        # dot size follows the spacing so a V never needs more than
        # MAX_V lanes: big dots for sparse contacts, small ones when dense
        r_dot = float(np.clip((self.MAX_V * gap - 2) / 2, self.MIN_DOT_R, self.DOT_R))
        step = 2 * r_dot + 2
        max_lanes = max(1, int(lane_area // step))
        lanes = v_lanes(len(ys), gap, step, max_lanes)
        cx = rect.left() + label_w + lane_area / 2 + 3
        ids = self._channel_ids(len(depths))
        spacing = np.array(tp.movingImg_resampled.GetSpacing())
        heights = np.linalg.norm((np.asarray(points, float)
                                  - np.asarray(tp.coords_deepest_point[shank_idx], float)) * spacing, axis=1) * 1000
        for rank, i in enumerate(order):
            x = cx + lanes[rank] * step
            y = ys[i]
            band_idx = ShankSidebarWidget._region_index_for_depth(cuts, depths[i])
            region = regions[band_idx]
            painter.setPen(QPen(QColor(0, 0, 0), 1))
            painter.setBrush(ShankSidebarWidget._high_contrast_color(region['color']))
            painter.drawEllipse(QPointF(x, y), r_dot, r_dot)
            self._dots.append((x, y, max(r_dot, 4), f"Ch {ids[i]}  ·  {region['name']}  ·  "
                                                    f"{heights[i]:.0f} µm above tip"))
        painter.restore()

        color = NEON_COLORS[tp.shank_colors.get(shank_idx, 0)][1]
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(*color), 2))
        painter.drawRoundedRect(rect, 3, 3)
        painter.end()

    def mouseMoveEvent(self, event):
        pos = event.position()
        best, best_d = None, None
        for x, y, r, text in self._dots:
            d = (x - pos.x()) ** 2 + (y - pos.y()) ** 2
            if d <= (r + 2) ** 2 and (best_d is None or d < best_d):
                best, best_d = text, d
        if best:
            QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), best, self)
        else:
            QtWidgets.QToolTip.hideText()


class ChannelRegionsPanel(QtWidgets.QWidget):
    """Fixed title ("Shank N · M channels") over a vertically scrolling
    ChannelRegionsColumn."""

    def __init__(self, tp, parent=None):
        super().__init__(parent)
        self.tp = tp
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.title = QtWidgets.QLabel()
        self.title.setAlignment(Qt.AlignCenter)
        font = self.title.font(); font.setPointSize(12); font.setBold(True)
        self.title.setFont(font)
        lay.addWidget(self.title)
        self.column = ChannelRegionsColumn(tp)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        self.scroll.setWidget(self.column)
        lay.addWidget(self.scroll, 1)

    def refresh(self):
        points = self.tp.channel_points.get(self.tp.shank_number)
        n = 0 if points is None else len(points)
        self.title.setText(f"Shank {self.tp.shank_number + 1}" + (f"  ·  {n} channels" if n else ""))
        self.column.refresh()


class ChannelRegionsToggle:
    """Adds the toggle button under 'Remove Shank' and swaps the rest of the
    shank column for a ChannelRegionsColumn while it's checked."""

    def __init__(self, tp):
        self.tp = tp
        ui = tp.ui
        self.column = ui.groupBox_73.parentWidget().layout()   # gridLayout_137
        self.button = QtWidgets.QPushButton(SHOW_TEXT)
        self.button.setObjectName("pushButton_showRegions")
        self.button.setCheckable(True)
        self.button.setMinimumHeight(30)
        self.button.setMaximumHeight(32)
        self.button.setToolTip("Show the anatomical region of every channel of the "
                               "selected shank in place of the rest of this column")
        ui.gridLayout_216.addWidget(self.button, 4, 0)
        self.view = ChannelRegionsPanel(tp)
        self.view.hide()
        self.column.addWidget(self.view, 1, 0, self.column.rowCount() - 1, 2)
        self._hidden = []
        self.button.toggled.connect(self.set_shown)

    def _column_widgets(self):
        for i in range(self.column.count()):
            w = self.column.itemAt(i).widget()
            if w is not None and w not in (self.tp.ui.groupBox_73, self.view):
                yield w

    def set_shown(self, shown):
        if shown:
            # remember what was visible so turning it off restores exactly
            # that (some column widgets are hidden on purpose, e.g. the DWI
            # PyL detection button)
            self._hidden = [w for w in self._column_widgets() if not w.isHidden()]
            for w in self._hidden:
                w.hide()
            self.view.show()
            self.view.refresh()
        else:
            self.view.hide()
            for w in self._hidden:
                w.show()
            self._hidden = []
        self.button.blockSignals(True)
        self.button.setChecked(shown)
        self.button.blockSignals(False)
        self.button.setText(HIDE_TEXT if shown else SHOW_TEXT)

    def refresh(self):
        self.view.refresh()
