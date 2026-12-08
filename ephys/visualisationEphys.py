# This Python file uses the following encoding: utf-8
import numpy as np
import pyqtgraph as pg
import pyqtgraph.exporters
from PySide6.QtCore import Qt
import os
import xml.dom.minidom as minidom

from gui_utils.busy_overlay import BusyOverlay

# Overlay styling per event kind. Ripples are gold and theta green so both can
# be on screen at once and still be told apart; half_width is the starting
# half-span when the user adds one by hand (ripples are tens of ms, theta
# segments seconds).
EVENT_STYLES = {
    'ripple': {'label': 'ripple', 'brush': (255, 200, 0, 50),
               'pen': (255, 200, 0, 120), 'half_width': 0.025},
    'theta':  {'label': 'theta',  'brush': (0, 220, 120, 45),
               'pen': (0, 220, 120, 120), 'half_width': 0.25},
}

# Theta cycle boundaries: dotted verticals in the same green as the segments.
# Above ~8 Hz a cycle is 125 ms, so a long window can ask for thousands of
# lines — past this many they would be solid ink anyway, so the overlay is
# skipped instead of drawn (see _refresh_theta_cycles).
THETA_CYCLE_PEN = (0, 220, 120, 170)
MAX_THETA_CYCLE_LINES = 500


def _force_continuous_curves(scene):
    """PlotCurveItem's 'auto' segmentedLineMode switches any wide/solid/opaque
    pen (width > 1, which is every data trace here -- see each widget's
    TRACE_PEN/HIGHLIGHT_PEN/SW_PEN/etc.) to painting disconnected per-sample
    line segments (QPainter.drawLines) instead of one continuous QPainterPath,
    purely as an on-screen speed optimization (PlotCurveItem._shouldUseDraw
    LineSegments). SVGExporter bakes whatever paint() actually does straight
    into the file, so that optimization turns every trace into hundreds of
    disjoint <path>/<line> fragments on export: they render with visible gaps
    at each sample (looks like dots, not a line) and there is no single object
    a vector editor (Inkscape/Illustrator) can click to select or edit "the
    trace" as a whole.

    Forcing continuous-path mode just for the scene items being exported (and
    restoring it right after, via _restore_curve_modes) keeps the fast
    segmented painting for normal on-screen interaction and makes each curve
    export as one continuous, selectable <path>."""
    restore = []
    for item in scene.items():
        if hasattr(item, 'setSegmentedLineMode'):
            restore.append((item, item.opts.get('segmentedLineMode', 'auto')))
            item.setSegmentedLineMode('off')
    return restore


def _restore_curve_modes(restore):
    for item, mode in restore:
        item.setSegmentedLineMode(mode)


def _force_full_resolution(scene):
    """PlotItem.addItem() unconditionally re-applies the PlotItem's OWN
    downsample/clip-to-view settings to every item added to it -- see
    PlotItem.addItem's `item.setDownsampling(*self.downsampleMode())` --
    regardless of what was passed to the PlotDataItem/PlotCurveItem
    constructor. Those settings are exactly what the plot's right-click
    context menu's "Downsample"/"Auto"/"peak" controls edit, so once that's
    been turned on for a plot (even just via that menu, not from any of our
    own code) every curve on it draws a min/max envelope instead of the real
    samples whenever more samples than pixel columns are visible -- which
    turns into a blocky zigzag once SVGExporter bakes it into a vector path
    far wider than one screen pixel. Good tradeoff for interactive
    scrolling over a long recording; wrong for an export meant to show the
    real trace. Forcing full resolution just for the duration of the export
    (and restoring after, via _restore_full_resolution) leaves on-screen
    behaviour, and whatever the user has that context menu set to,
    untouched."""
    restore = []
    for item in scene.items():
        if hasattr(item, 'setDownsampling') and hasattr(item, 'opts'):
            restore.append((item, item.opts.get('downsample', 1),
                             item.opts.get('autoDownsample', False),
                             item.opts.get('downsampleMethod', 'peak'),
                             item.opts.get('clipToView', False)))
            item.setDownsampling(ds=1, auto=False)
            item.setClipToView(False)
    return restore


def _restore_full_resolution(restore):
    for item, ds, auto, method, clip in restore:
        item.setDownsampling(ds=ds, auto=auto, method=method)
        item.setClipToView(clip)


def _localize_curve_x(scene):
    """SVGExporter writes each curve's path in the item's own coordinates, with
    limited precision. Curves whose x are absolute recording times (e.g. 958.331
    ... 959.331 s) therefore get rounded to ~10 ms, so ~20 neighbouring samples
    share one x and the trace exports as a staircase. Move the time offset into
    the item position (x_local = x - x0, item.setPos(x0, 0)): same picture, but
    the path coordinates are now small numbers that keep full precision.
    Returns what _restore_curve_x needs to undo it."""
    import numpy as np
    restore = []
    for item in scene.items():
        if not (hasattr(item, 'getData') and hasattr(item, 'setData') and hasattr(item, 'curve')):
            continue
        x, y = item.getData()
        if x is None or len(x) == 0 or abs(float(x[0])) < 1.0:
            continue
        x0 = float(x[0])
        restore.append((item, x, y))
        item.setData(np.asarray(x) - x0, y)
        item.setPos(x0, 0)
    return restore


def _restore_curve_x(restore):
    for item, x, y in restore:
        item.setPos(0, 0)
        item.setData(x, y)


def _smooth_svg_images(file_path):
    """Make embedded rasters (ImageItem: CSD map, spectrograms, ...) look like
    the GUI instead of blocky.

    1. pyqtgraph's SVGExporter tags each image with image-rendering=
       "optimizeSpeed" and adds a CSS rule forcing pixelated/crisp-edges;
       both are dropped.
    2. Not every viewer interpolates a low-res embedded image when it is
       stretched (Illustrator/Inkscape/preview tools often use nearest
       neighbour). The GUI draws it with Qt's smooth transform, so the PNG
       itself is resampled (bicubic-quality Qt smooth transform) to about
       four times its on-page size. Page layout is unchanged: the <image>
       width/height attributes stay the same, only the pixels get denser."""
    import re, base64
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage

    with open(file_path, encoding='utf-8') as f:
        text = f.read()
    text = re.sub(r'\s*image-rendering="[^"]*"', '', text)
    text = re.sub(r'<style>.*?</style>', '', text, flags=re.S)

    def scale_of(pos):
        """|a|, |d| of the closest enclosing matrix(a,0,0,d,e,f) transform."""
        m = None
        for m in re.finditer(r'transform="matrix\(([^)]*)\)"', text[:pos]):
            pass
        if m is None:
            return 1.0, 1.0
        v = [float(x) for x in m.group(1).split(',')]
        return abs(v[0]), abs(v[3])

    def upsample(m):
        tag = m.group(0)
        w = re.search(r'\swidth="([\d.]+)"', tag)
        h = re.search(r'\sheight="([\d.]+)"', tag)
        href = re.search(r'href="data:image/png;base64,([^"]+)"', tag)
        if not (w and h and href):
            return tag
        sx, sy = scale_of(m.start())
        img = QImage()
        img.loadFromData(QByteArray(base64.b64decode(href.group(1))), 'PNG')
        if img.isNull():
            return tag
        # only upscale axes that are shown larger than their pixel count;
        # skip 1-px-wide strips (the colour bar) on that axis
        tw = img.width()
        th = img.height()
        if img.width() > 1:
            tw = min(8000, max(img.width(), int(round(float(w.group(1)) * sx * 4))))
        if img.height() > 1:
            th = min(8000, max(img.height(), int(round(float(h.group(1)) * sy * 4))))
        if (tw, th) == (img.width(), img.height()):
            return tag
        img = img.convertToFormat(QImage.Format_ARGB32).scaled(
            tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        buf = QBuffer()
        buf.open(QIODevice.WriteOnly)
        img.save(buf, 'PNG')
        b64 = base64.b64encode(bytes(buf.data())).decode('ascii')
        return tag[:href.start(1)] + b64 + tag[href.end(1):]

    text = re.sub(r'<image\b[^>]*>', upsample, text)
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(text)


def _flatten_svg_groups(file_path):
    """SVGExporter wraps each data curve in its own chain of purely structural
    groups -- one per GraphicsItem it passed through plus one for the
    ViewBox's clip region (ViewBox -> clip-group -> PlotDataItem_N ->
    PlotCurveItem_N -> colour-group -> path). None of that carries a real
    transform (coordinates are already baked in by correctCoordinates); it
    only exists because each item/colour/clip was captured as its own SVG
    fragment and glued back together as nested <g>s.

    A click in a vector editor (Inkscape/Illustrator) selects the outermost
    group under the pointer, so with that nesting every curve's click target
    is the shared wrapper around ALL curves, not the one curve -- the whole
    plot moves together instead of one trace at a time. The axis/channel
    labels don't have this problem because AxisItem draws all of its ticks
    in one paint() call, so they land as flat <text> siblings one level
    down, with no per-label grouping.

    This collapses every one of those structural <g>s after export: each
    group's attributes (clip-path, colour, stroke width, ...) are copied onto
    its child(ren) first -- exactly what SVG's own inheritance would already
    do visually -- then the now-redundant group is removed and its children
    spliced into its place. Groups that still carry a `transform` (the axis
    label positioning groups) are left alone since that transform is not
    baked into their children's own coordinates. The end result is that each
    curve ends up as one flat, directly clickable/movable <path>."""
    doc = minidom.parse(file_path)
    changed = True
    while changed:
        changed = False
        for g in doc.getElementsByTagName('g'):
            if g.getAttribute('transform'):
                continue
            parent = g.parentNode
            if parent is None:
                continue
            children = [c for c in g.childNodes if c.nodeType == c.ELEMENT_NODE]
            if not children:
                continue
            # A clip-path (or any other attribute) pushed onto a child that has
            # its OWN transform would be evaluated inside that transform's
            # coordinate system instead of this (untransformed) one -- e.g. the
            # ViewBox's clip rect, in absolute scene coordinates, would get
            # re-scaled by an ImageItem's local-to-scene matrix and shrink to a
            # sliver. Leave this wrapper in place rather than risk that.
            if any(ch.getAttribute('transform') for ch in children):
                continue
            attrs = g.attributes
            for ch in children:
                for i in range(attrs.length):
                    attr = attrs.item(i)
                    if not ch.hasAttribute(attr.name):
                        ch.setAttribute(attr.name, attr.value)
            for ch in children:
                parent.insertBefore(ch, g)
            parent.removeChild(g)
            changed = True
            break  # child list of other nodes may have changed too; rescan
    with open(file_path, 'wb') as fh:
        fh.write(doc.toxml(encoding='utf-8'))


def _plot_widget_for_export(widget):
    """The real pg.PlotWidget (a QGraphicsView) backing one of
    save_selected_plots' exportable widgets, for SVGExporter -- it needs
    the actual scene-owning widget, not a PlotItem. PgWidget
    (ephys_utils/pgwidget.py) names that widget .plot; every other
    exportable widget (SpikeRuster, LFPSpectrogram, CSDWidget,
    AllChannelsSpectrogram, ThetaPhaseReversalWidget) keeps .plot for its
    PlotItem instead and names the PlotWidget itself .plot_widget (see each
    one's own __init__)."""
    return getattr(widget, 'plot_widget', None) or getattr(widget, 'plot', None)


class VisualisationEphys:
    def __init__(self,MW,Vis3D,Ephys):
        self.MW = MW
        self.Vis3D = Vis3D
        self.Ephys = Ephys
        #self.Ephys.ephys_data.read_data = read_data
        self.total_ch_visible = 20
        duration = 0.5

        self.MW.ui.spinBox_startMin.setMaximum(int(self.Ephys.ephys_data.t_stop*60))
        self.MW.ui.spinBox_duration.setMaximum(int((self.Ephys.ephys_data.t_stop-self.Ephys.ephys_data.t_start)*1000))

        self.time_start = int(self.Ephys.ephys_data.t_stop/2)
        self.time_end = self.time_start + duration

        time_start_min = int(self.time_start/60)
        time_start_sec = int(self.time_start - time_start_min*60)
        time_start_ms = int((self.time_start - time_start_min*60-time_start_sec)*1000)
        self.MW.ui.spinBox_startMin.setValue(time_start_min) #min
        self.MW.ui.spinBox_startS.setValue(time_start_sec) #sec
        self.MW.ui.spinBox_startMs.setValue(time_start_ms) #ms
        self.MW.ui.spinBox_startMs.setMaximum(int((float(self.Ephys.ephys_data.t_stop.magnitude-self.Ephys.ephys_data.t_start.magnitude))*1000))
        self.MW.ui.spinBox_startS.setMaximum(int((float(self.Ephys.ephys_data.t_stop.magnitude-self.Ephys.ephys_data.t_start.magnitude))*1000))

        self.current_mode = 'broadband'
        # per kind ('ripple' / 'theta'): the (n_events, 2) second-based array set
        # after detection, its LinearRegionItems, its .npy path and its visibility
        self.events = {kind: None for kind in EVENT_STYLES}
        self._event_items = {kind: [] for kind in EVENT_STYLES}
        self._event_save_path = {kind: None for kind in EVENT_STYLES}
        self._events_visible = {kind: True for kind in EVENT_STYLES}
        # only one event is ever edited at a time, whatever its kind
        self._editing_region = None    # LinearRegionItem currently being edited
        self._editing_kind = None      # which kind that region belongs to
        self._editing_event_idx = None # its row in self.events[kind]
        self._editing_is_new = False   # True when editing a freshly-added event
        # theta cycle boundaries (ascending times in s, whole recording) and the
        # InfiniteLines currently drawn for the visible window
        self.theta_cycles = None
        self._theta_cycle_items = []
        self._theta_cycles_visible = True

        self.MW.ui.spinBox_duration.setValue(duration*1000)
        self.MW.ui.horizontalSlider_ephys.setMaximum(int((float(self.Ephys.ephys_data.t_stop.magnitude-self.Ephys.ephys_data.t_start.magnitude)-duration)*1000))
        self.MW.ui.horizontalSlider_ephys.setValue(self.time_start*1000) #sec

        self.MW.ui.spinBox_startMin.editingFinished.connect(self.change_start_end_time)
        self.MW.ui.spinBox_startS.editingFinished.connect(self.change_start_end_time)
        self.MW.ui.spinBox_startMs.editingFinished.connect(self.change_start_end_time)
        self.MW.ui.spinBox_duration.editingFinished.connect(self.change_start_end_time)
        self.MW.ui.horizontalSlider_ephys.valueChanged.connect(self.change_start_end_time_slider)

        self.MW.ui.pushButton_zoomOut.clicked.connect(self.MW.ui.widget_pgEphys.zoomOut)
        self.MW.ui.pushButton_zoomReset.clicked.connect(self.MW.ui.widget_pgEphys.zoomReset)
        self.MW.ui.pushButton_exportCSD.clicked.connect(self.export_csd)

        self.MW.ui.pushButton_next_rippl.clicked.connect(self.next_ripple)
        self.MW.ui.pushButton_prev_rippl.clicked.connect(self.prev_ripple)
        self.MW.ui.pushButton_addRipple.clicked.connect(self.add_ripple)

        self.MW.ui.checkBox_ripplAI.setChecked(True)
        self.MW.ui.checkBox_ripplAI.toggled.connect(self.set_ripple_visibility)

        self.MW.ui.pushButton_next_theta.clicked.connect(self.next_theta)
        self.MW.ui.pushButton_prev_theta.clicked.connect(self.prev_theta)
        self.MW.ui.pushButton_add_theta.clicked.connect(self.add_theta)

        self.MW.ui.checkBox_theta.setChecked(True)
        self.MW.ui.checkBox_theta.toggled.connect(self.set_theta_visibility)

        # optional: a "Cycles" checkbox next to the theta controls toggles the
        # dotted cycle boundaries. Without it in the .ui they are simply always on.
        self.MW.ui.checkBox_thetaCycles.toggled.connect(self.set_theta_cycle_visibility)

        self.MW.ui.pushButton_Timenext.clicked.connect(lambda: self.step_time(+0.5))
        self.MW.ui.pushButton_Timeprev.clicked.connect(lambda: self.step_time(-0.5))

        # create and electrode table
        self.Vis3D.table_excel = self.MW.ui.tableWidget_ephys
        self.Vis3D.fill_table(self.Ephys.ephys_data.all_channels,self.Ephys.ephys_data.dead_channels)
        self.Vis3D.table_excel.cellClicked.connect(self.Vis3D.on_table_click)

        # export ephys plots to PNG or SVG (groupBox_3 on the "Popups for
        # ephys" tab)
        self.MW.ui.pushButton_saveData.setText("Export Plots...")
        self.MW.ui.pushButton_saveData.clicked.connect(self.open_save_plots_popup)
        self.MW.ui.pushButton_folder.clicked.connect(self.browse_save_plots_folder)
        self.MW.ui.pushButton_toggleFormat.clicked.connect(self.toggle_plot_export_format)
        self.MW.ui.buttonBox_okcancel.accepted.connect(self.save_selected_plots)
        self.MW.ui.buttonBox_okcancel.rejected.connect(self.cancel_save_plots)


    def show_broadband(self):
        self.current_mode = 'broadband'
        vb = self.MW.ui.widget_pgEphys.plot.getViewBox()
        x_range, y_range = vb.viewRange()
        self.visualize_data(self.displayed_channels)
        self.MW.ui.widget_pgEphys.plot.setXRange(*x_range, padding=0)
        self.MW.ui.widget_pgEphys.plot.setYRange(*y_range, padding=0)

    def show_lfp(self):
        if self.Ephys.ephys_data.lfp_memmap is None:
            return
        self.current_mode = 'lfp'
        vb = self.MW.ui.widget_pgEphys.plot.getViewBox()
        x_range, y_range = vb.viewRange()
        self.visualize_data(self.displayed_channels)
        self.MW.ui.widget_pgEphys.plot.setXRange(*x_range, padding=0)
        self.MW.ui.widget_pgEphys.plot.setYRange(*y_range, padding=0)

    def visualize_data(self, channels):
        if self.time_start == self.time_end or channels == []:
            if channels == []:
                self.MW.ui.widget_pgEphys.plot.clear()
                self.displayed_channels = channels
                for index, _ in enumerate(self.Ephys.ephys_data.all_channels):
                    self.ephys_lines[index] = None
            return

        self.MW.ui.widget_pgEphys.xMin = self.time_start
        self.MW.ui.widget_pgEphys.xMax = self.time_end

        if self.current_mode == 'lfp' and self.Ephys.ephys_data.lfp_memmap is not None:
            sr = self.Ephys.ephys_data.lfp_sample_rate
            s0 = int(self.time_start * sr)
            s1 = int(self.time_end * sr)
            # lfp_memmap shape: (n_channels, n_lfp_samples); channel IDs == physical row indices
            raw_slice = self.Ephys.ephys_data.lfp_memmap[channels, s0:s1].T.astype(np.float32) * 0.195
            times = np.linspace(self.time_start, self.time_end, raw_slice.shape[0])
            self.displayed_channels, self.ephys_lines = self.MW.ui.widget_pgEphys.plot_ephys(times, raw_slice, channels)
        else:
            signal = self.Ephys.ephys_data.read_data.analogsignals[0].load(
                time_slice=(self.time_start, self.time_end), channel_indexes=channels)
            self.displayed_channels, self.ephys_lines = self.MW.ui.widget_pgEphys.plot_ephys(
                signal.times, signal.magnitude, channels)

        if self.Ephys.ephys_data.digitalin is not None:
            dtimes, camera_state, led_state = self.Ephys.ephys_data.digitalin.time_slice(
                self.time_start, self.time_end)
            self.MW.ui.widget_pgEphys.plot_digitalin(dtimes, camera_state, led_state)

        # highlight channel, even after time scrolling
        if self.Vis3D.table_excel.currentRow() != -1:
            self.highlight_channel(ch_idx=self.Vis3D.table_excel.currentRow())

        self._refresh_event_overlay()

        ruster = getattr(self, 'spike_ruster', None)
        if ruster is not None:
            ruster.update_view(self.time_start, self.time_end)

        self.update_spectrogram()
        self.update_csd()
        self.update_channel_spectrogram()
        self.update_theta_phase()

    def teardown(self):
        """Stops any in-flight prewarm worker on the spectrogram/CSD widgets
        this view owns -- called from InitEphys.teardown() before the ephys
        dock is closed/deleteLater()d, so a prewarm still running from
        prewarm_tabs() can't have its late done/failed signal race pyvistaqt's
        own parent().destroyed -> plotter.close() teardown of the dock's VTK
        widget (see each widget's own teardown() / stop_worker)."""
        for spec in getattr(self, 'spectrograms', []):
            spec.teardown()
        csd = getattr(self, 'csd_widget', None)
        if csd is not None:
            csd.teardown()
        channel_spec = getattr(self, 'channel_spectrogram', None)
        if channel_spec is not None:
            channel_spec.teardown()
        theta_phase = getattr(self, 'theta_phase_widget', None)
        if theta_phase is not None:
            theta_phase.teardown()

    def prewarm_tabs(self):
        """Force-compute the LFP spectrogram, CSD and all-channels spectrogram
        once regardless of which tabWidget_LFP tab is currently in front,
        right after a file/tag finishes loading (see InitEphys.open_dat) --
        so the first click on any of those tabs shows an already-computed map
        instead of triggering the compute right then.

        Calls each widget's own prewarm() (see their class docstrings)
        instead of update_view(force=True): a tag/file load already has
        enough synchronous GUI rebuilding to do without piling a multi-
        second wavelet/kCSD computation on top of it, so prewarm backgrounds
        the actual computation on its own worker thread and applies the
        result once it's ready, instead of blocking here.

        Backgrounding it doesn't make the CPU cost disappear -- up to three
        heavy computations (a full-probe CWT, a kCSD cross-validation, ...)
        now run concurrently right after the tag-load overlay closes, and
        contend with the GUI thread for the GIL enough that the window can
        still feel briefly unresponsive. An overlay stays up for exactly
        that window (tracked via each prewarm's on_finished callback) so it
        reads as "still working", not as a hang."""
        channels = getattr(self, 'displayed_channels', []) or []
        specs = getattr(self, 'spectrograms', [])
        csd = getattr(self, 'csd_widget', None)
        channel_spec = getattr(self, 'channel_spectrogram', None)

        pending = len(specs) + (1 if csd is not None else 0) + (1 if channel_spec is not None else 0)
        if pending == 0:
            return

        overlay = BusyOverlay(self.MW, "Computing spectrograms…")
        overlay.setGeometry(self.MW.rect())
        overlay.raise_()
        overlay.show()
        remaining = [pending]

        def on_one_finished():
            remaining[0] -= 1
            if remaining[0] <= 0:
                overlay.close()

        for spec in specs:
            channel = spec.channel
            if channel is None or (channels and channel not in channels):
                channel = channels[0] if channels else None
            spec.prewarm(
                self.Ephys.ephys_data.lfp_memmap,
                self.Ephys.ephys_data.lfp_sample_rate,
                self.time_start, self.time_end, channel=channel,
                on_finished=on_one_finished,
            )

        if csd is not None:
            active_channels, ele_pos_1d = self._csd_inputs()
            csd.prewarm(
                self.Ephys.ephys_data.lfp_memmap,
                self.Ephys.ephys_data.lfp_sample_rate,
                self.time_start, self.time_end,
                active_channels, ele_pos_1d=ele_pos_1d,
                on_finished=on_one_finished,
            )

        if channel_spec is not None:
            active_channels, ele_pos_1d = self._csd_inputs()
            channel_spec.prewarm(
                self.Ephys.ephys_data.lfp_memmap,
                self.Ephys.ephys_data.lfp_sample_rate,
                self.time_start, self.time_end,
                active_channels, ele_pos_1d=ele_pos_1d,
                ripple_events=self.events.get('ripple'),
                ripple_channels=self._ripple_detection_channels(),
                on_finished=on_one_finished,
            )

        # cheap (a bandpass + Hilbert transform over the visible window), so
        # unlike the three above this just runs inline rather than through
        # BusyWorker/the overlay's pending count
        self.update_theta_phase(force=True)

    def update_spectrogram(self, force=False):
        """Redraw the LFP spectrogram for the window currently shown in the ephys
        plot / spike raster. No-op until the widget is created."""
        channels = getattr(self, 'displayed_channels', []) or []

        for spec in getattr(self, 'spectrograms', []):
            channel = spec.channel
            if channel is None or (channels and channel not in channels):
                channel = channels[0] if channels else None

            spec.update_view(
                self.Ephys.ephys_data.lfp_memmap,
                self.Ephys.ephys_data.lfp_sample_rate,
                self.time_start, self.time_end, channel=channel,
                force=force,
            )

    def _csd_inputs(self):
        """Channels (displayed, minus dead) and their 1D depth positions (mm) —
        exactly what the CSD map is built from, so the display and the export
        share one source of truth. ele_pos_1d is atlas-derived when available,
        else None (the widget then falls back to uniform spacing)."""
        channels = getattr(self, 'displayed_channels', []) or []
        # drop dead/skipped channels: their flat or noisy LFP would otherwise
        # corrupt the kCSD interpolation and leave a bogus band in the map
        dead = set(getattr(self.Ephys.ephys_data, 'dead_channels', None) or [])
        channels = [ch for ch in channels if ch not in dead]

        ele_pos_1d = None
        coords_list = getattr(self.Vis3D, 'coords_list', None)
        chMap = getattr(self.Vis3D, 'chMap', None)
        if coords_list is not None and chMap is not None and len(channels) >= 2:
            ch_to_pos = {chMap[i]: coords_list[i] for i in range(len(chMap))}
            positions = np.array([ch_to_pos[ch] for ch in channels if ch in ch_to_pos])
            if positions.shape[0] == len(channels) and positions.shape[0] >= 2:
                # project onto first principal axis of the probe
                centered = positions - positions.mean(axis=0)
                _, _, Vt = np.linalg.svd(centered, full_matrices=False)
                depths = centered @ Vt[0]   # shape (n,)
                # orient so chMap[0] (surface entry) has the smallest value
                surface_ch = chMap[0]
                if surface_ch in channels:
                    surf_depth = depths[list(channels).index(surface_ch)]
                    if surf_depth > np.median(depths):
                        depths = -depths
                depths = depths - depths.min()
                ele_pos_1d = depths.reshape(-1, 1)
        return channels, ele_pos_1d

    def update_csd(self, force=False):
        """Recompute and redraw the kCSD heatmap. No-op until the widget is created."""
        csd = getattr(self, 'csd_widget', None)
        if csd is None:
            return

        channels, ele_pos_1d = self._csd_inputs()
        if len(channels) < 2:
            csd._clear()
            return

        csd.update_view(
            self.Ephys.ephys_data.lfp_memmap,
            self.Ephys.ephys_data.lfp_sample_rate,
            self.time_start, self.time_end,
            active_channels=channels,
            ele_pos_1d=ele_pos_1d,
            force=force,
        )

    def update_channel_spectrogram(self, force=False):
        """Redraw the frequency x channel wavelet map for the middle of the
        window currently shown in the ephys plot. Same channels and depth order
        as the CSD, so a feature sits on the same row in both. No-op until the
        widget is created."""
        spec = getattr(self, 'channel_spectrogram', None)
        if spec is None:
            return

        channels, ele_pos_1d = self._csd_inputs()
        if len(channels) < 2:
            spec._clear()
            return

        spec.update_view(
            self.Ephys.ephys_data.lfp_memmap,
            self.Ephys.ephys_data.lfp_sample_rate,
            self.time_start, self.time_end,
            active_channels=channels,
            ele_pos_1d=ele_pos_1d,
            ripple_events=self.events.get('ripple'),
            ripple_channels=self._ripple_detection_channels(),
            force=force,
        )

    def update_theta_phase(self, force=False):
        """Redraw the theta phase-reversal weave (pyl = row 0). Same channels
        and depth order as the CSD/all-channels-spectrogram tabs. No-op until
        the widget is created."""
        widget = getattr(self, 'theta_phase_widget', None)
        if widget is None:
            return

        channels, ele_pos_1d = self._csd_inputs()
        if len(channels) < 2:
            widget._clear()
            return

        widget.update_view(
            self.Ephys.ephys_data.lfp_memmap,
            self.Ephys.ephys_data.lfp_sample_rate,
            self.time_start, self.time_end,
            active_channels=channels,
            ele_pos_1d=ele_pos_1d,
            pyl_channel=self.Vis3D.get_pyl_channel(),
            theta_events=self.events.get('theta'),
            force=force,
        )

    def _ripple_detection_channels(self):
        """Channels rippl-AI detection was run on (saved alongside the ripple
        events at detection time), so the all-channels spectrogram's ripple
        mode can find each ripple's true peak instead of just its
        (start+end)/2 midpoint. None if ripples were never detected this
        session."""
        lfp_path = getattr(self.Ephys.ephys_data, 'lfp_path', None)
        if not lfp_path:
            return None
        settings_path = os.path.splitext(lfp_path)[0] + '_ripples_settings.json'
        settings = self.Ephys._load_ripple_settings(settings_path)
        return settings.get('channels') if settings else None

    def export_csd(self):
        """Solve the kCSD over the whole recording (same channels, geometry and
        cross-validated parameters as the on-screen map) and stream it to a raw
        float32 binary + JSON sidecar. Wired to pushButton_exportCSD."""
        from PySide6.QtWidgets import (QFileDialog, QProgressDialog, QMessageBox,
                                       QApplication)
        from PySide6.QtCore import Qt

        csd = getattr(self, 'csd_widget', None)
        if csd is None or self.Ephys.ephys_data.lfp_memmap is None:
            QMessageBox.warning(self.MW, 'Export CSD', 'No LFP data / CSD widget loaded.')
            return
        channels, ele_pos_1d = self._csd_inputs()
        if len(channels) < 2:
            QMessageBox.warning(self.MW, 'Export CSD',
                                'Need at least 2 live channels to export a CSD.')
            return

        path = os.path.join(os.path.dirname(dat_path),os.path.splitext(os.path.basename(dat_path))[0] + '_csd.bin')

        dlg = QProgressDialog('Exporting CSD…', 'Cancel', 0, 100, self.MW)
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        dlg.setValue(0)

        def prog(frac):
            dlg.setValue(int(frac * 100))
            QApplication.processEvents()
            if dlg.wasCanceled():
                raise KeyboardInterrupt

        try:
            meta = csd.export_csd(
                self.Ephys.ephys_data.lfp_memmap,
                self.Ephys.ephys_data.lfp_sample_rate,
                channels, ele_pos_1d, path, progress=prog)
            dlg.setValue(100)
            QMessageBox.information(
                self.MW, 'Export CSD',
                f"Wrote {meta['shape'][0]}×{meta['shape'][1]} CSD (depth×time)\n"
                f"to {meta['bin_file']} (+ .json sidecar).")
        except KeyboardInterrupt:
            QMessageBox.information(self.MW, 'Export CSD', 'Export cancelled.')
        except Exception as e:
            import traceback
            traceback.print_exc()
            QMessageBox.critical(self.MW, 'Export CSD', f'Export failed: {e}')
        finally:
            dlg.close()

    def _save_plots_targets(self):
        """(checkbox, filename lineEdit, plot widget-or-None) for each row of
        groupBox_3 on the 'Popups for ephys' tab. Widget is None when that
        plot hasn't been created yet (e.g. no spike sorting loaded)."""
        specs = getattr(self, 'spectrograms', [])
        return [
            (self.MW.ui.checkBox_saveTrace, self.MW.ui.lineEdit_saveTrace,
             self.MW.ui.widget_pgEphys),
            (self.MW.ui.checkBox_saveSpikeRuster, self.MW.ui.lineEdit_saveSpikeRuster,
             getattr(self, 'spike_ruster', None)),
            (self.MW.ui.checkBox_saveSpectrogram, self.MW.ui.lineEdit_saveSpectrogram,
             specs[0] if specs else None),
            (self.MW.ui.checkBox_saveCSD, self.MW.ui.lineEdit_saveCSD,
             getattr(self, 'csd_widget', None)),
            (self.MW.ui.checkBox_saveChannelSpectrogram, self.MW.ui.lineEdit_saveChannelSpectrogram,
             getattr(self, 'channel_spectrogram', None)),
            (self.MW.ui.checkBox_saveThetaPhase, self.MW.ui.lineEdit_saveThetaPhase,
             getattr(self, 'theta_phase_widget', None)),
        ]

    def open_save_plots_popup(self):
        """Wired to pushButton_saveData: greys out rows whose plot doesn't
        exist yet, then shows groupBox_3 as a floating, non-modal popup
        (reparented the same way change_anatRegion.py pulls
        groupBox_ChangeanatRegion into its own dialog -- see
        Change_AnatRegion.__init__). Non-modal + an explicit Qt.Window flag
        keeps it a fully independent top-level window: an application-modal
        dialog (.exec()) gets treated as attached to its parent by some
        window managers, so dragging it also drags/resizes the main window."""
        from datetime import datetime
        timestamp = datetime.now().strftime('%H%M')
        trace_name = 'raw_data' if self.current_mode == 'broadband' else 'lfp_data'
        default_names = {
            self.MW.ui.lineEdit_saveTrace: trace_name,
            self.MW.ui.lineEdit_saveSpikeRuster: 'spike_ruster',
            self.MW.ui.lineEdit_saveSpectrogram: 'lfp_spectrogram',
            self.MW.ui.lineEdit_saveCSD: 'current_source_density',
            self.MW.ui.lineEdit_saveChannelSpectrogram: 'channel_spectrogram',
            self.MW.ui.lineEdit_saveThetaPhase: 'theta_phase',
        }
        for line_edit, name in default_names.items():
            line_edit.setText(f"{name}_{timestamp}.png")
        # filenames above always reset to .png on (re)open, so the toggle
        # button must match -- otherwise it could claim "Format: SVG" right
        # next to a row of freshly-reset .png names.
        self.MW.ui.pushButton_toggleFormat.setText("Format: PNG")

        # default output folder to where the recording's .dat file lives;
        # only if not already set, so a folder picked earlier is kept on reopen
        if not self.MW.ui.lineEdit.text().strip():
            self.MW.ui.lineEdit.setText(os.path.dirname(self.Ephys.ephys_data.file_path))

        for checkbox, line_edit, widget in self._save_plots_targets():
            available = widget is not None
            checkbox.setEnabled(available)
            line_edit.setEnabled(available)
            if not available:
                checkbox.setChecked(False)

        if getattr(self, '_save_plots_dialog', None) is None:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QDialog, QVBoxLayout, QLayout
            dialog = QDialog(self.MW, Qt.Window)
            dialog.setWindowTitle('Export Plots')
            dialog.setModal(False)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.addWidget(self.MW.ui.groupBox_3)
            # fit the dialog exactly to groupBox_3's own layout instead of an
            # arbitrary default window size -- otherwise Qt stretches every
            # checkbox row evenly to fill the extra space, making each one
            # look like a big square.
            layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
            self._save_plots_dialog = dialog

        self._save_plots_dialog.show()
        self._save_plots_dialog.raise_()
        self._save_plots_dialog.activateWindow()

    def browse_save_plots_folder(self):
        from PySide6.QtWidgets import QFileDialog
        folder = QFileDialog.getExistingDirectory(self.MW, 'Select Output Folder')
        if folder:
            self.MW.ui.lineEdit.setText(folder)

    def toggle_plot_export_format(self):
        """pushButton_toggleFormat: swaps every plot's filename (every row,
        regardless of which are checked/enabled) between .png and .svg in
        one click, instead of retyping each one. Which way it switches is
        read off the button's own current label, then flipped -- not off
        any per-line-edit state, so it stays correct even if one filename
        was hand-edited to a different extension in between clicks."""
        to_svg = self.MW.ui.pushButton_toggleFormat.text().strip().endswith('PNG')
        new_ext = '.svg' if to_svg else '.png'
        for _, line_edit, _ in self._save_plots_targets():
            name = line_edit.text().strip()
            if not name:
                continue
            base, ext = os.path.splitext(name)
            if ext.lower() in ('.png', '.jpg', '.jpeg', '.svg'):
                line_edit.setText(base + new_ext)
            else:
                line_edit.setText(name + new_ext)
        self.MW.ui.pushButton_toggleFormat.setText(f"Format: {'SVG' if to_svg else 'PNG'}")

    def _show_for_export(self, widget, tab_restores):
        """Switch every QTabWidget ancestor of `widget` to the tab that
        actually contains it, recording (tab_widget, previous_index) in
        tab_restores the first time each tab_widget is touched.

        A QTabWidget never gives a page a real resize/layout pass while it
        isn't the current tab -- its pyqtgraph PlotWidget just sits at its
        default 640x480 size hint. On screen that's invisible (the page
        itself isn't shown, so nothing paints), but SVGExporter doesn't care
        about on-screen visibility: it bakes whatever transform the ViewBox
        currently has into the exported path data, so a plot on a tab the
        user never clicked into exports with that stale 640x480 transform --
        coordinates thousands of units outside the real canvas. Switching to
        the real tab first forces Qt to lay it out at its actual size before
        export."""
        from PySide6.QtWidgets import QTabWidget, QApplication
        chain = [widget]
        while chain[-1] is not None:
            chain.append(chain[-1].parentWidget())

        # QTabWidget.addTab reparents each page under its own internal
        # QStackedWidget, not the QTabWidget itself -- so the page's real
        # ancestor one level up is that stack, never the QTabWidget directly.
        # Match every QTabWidget found in the chain against every CLOSER
        # (earlier) entry instead of just the adjacent one, since one of
        # those closer entries is the actual registered page.
        for i, node in enumerate(chain):
            if not isinstance(node, QTabWidget):
                continue
            for candidate in chain[:i]:
                idx = node.indexOf(candidate)
                if idx != -1:
                    if node not in tab_restores:
                        tab_restores[node] = node.currentIndex()
                    node.setCurrentIndex(idx)
                    break
        QApplication.processEvents()

    def save_selected_plots(self):
        """Wired to buttonBox_okcancel.accepted: writes out each checked
        widget's current plot. A name ending in .svg exports the real
        vector scene (pyqtgraph.exporters.SVGExporter, via
        _plot_widget_for_export) instead of a PNG screenshot -- exporting
        the PlotWidget's own scene() rather than just its PlotItem so
        anything added straight to the scene rather than as a PlotItem
        child (e.g. AllChannelsSpectrogram's depth-profile ViewBox overlay)
        is still included. Any other/no recognized extension falls back to
        the original QWidget.grab() raster screenshot.

        Every widget here lives on some QTabWidget's page (tabWidget_LFP's,
        or an outer one of those); _show_for_export makes sure each one is
        actually laid out at its real size right before its own export, not
        just whichever tab happened to be open -- see its docstring. The
        tabs the user actually had open are restored once every checked
        widget is done."""
        from PySide6.QtWidgets import QMessageBox

        folder = self.MW.ui.lineEdit.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(self.MW, 'Export Plots', 'Please choose a valid output folder first.')
            return

        BusyOverlay(self._save_plots_dialog, "Exporting plots…").run(self._do_save_selected_plots, folder)

    def _do_save_selected_plots(self, folder):
        from PySide6.QtWidgets import QMessageBox, QApplication

        tab_restores = {}
        saved = []
        for checkbox, line_edit, widget in self._save_plots_targets():
            if not checkbox.isChecked() or widget is None:
                continue
            self._show_for_export(widget, tab_restores)
            name = line_edit.text().strip() or checkbox.text().replace(' ', '_')
            if name.lower().endswith('.svg'):
                plot_widget = _plot_widget_for_export(widget)
                restore = _force_continuous_curves(plot_widget.scene())
                res_restore = _force_full_resolution(plot_widget.scene())
                x_restore = (_localize_curve_x(plot_widget.scene())
                             if widget in (getattr(self, 'csd_widget', None), self.MW.ui.widget_pgEphys)
                             else [])
                out_path = os.path.join(folder, name)
                try:
                    pyqtgraph.exporters.SVGExporter(plot_widget.scene()).export(out_path)
                finally:
                    _restore_curve_x(x_restore)
                    _restore_full_resolution(res_restore)
                    _restore_curve_modes(restore)
                _flatten_svg_groups(out_path)
                _smooth_svg_images(out_path)
            else:
                if name.lower().endswith(('.jpg', '.jpeg')):
                    fmt = 'JPG'
                else:
                    if not name.lower().endswith('.png'):
                        name += '.png'
                    fmt = 'PNG'
                widget.grab().save(os.path.join(folder, name), fmt)
            saved.append(name)

        for tab_widget, prev_idx in tab_restores.items():
            tab_widget.setCurrentIndex(prev_idx)
        if tab_restores:
            QApplication.processEvents()

        if saved:
            QMessageBox.information(self.MW, 'Export Plots',
                                     f"Saved {len(saved)} image(s) to:\n{folder}")
        self._save_plots_dialog.accept()

    def cancel_save_plots(self):
        self._save_plots_dialog.reject()

    def change_start_end_time(self):
        self.time_start = min(self.MW.ui.spinBox_startMin.value()*60 + self.MW.ui.spinBox_startS.value() + self.MW.ui.spinBox_startMs.value()/1000,self.Ephys.ephys_data.t_stop.magnitude-self.MW.ui.spinBox_duration.value()/1000)

        self.time_end = self.time_start + self.MW.ui.spinBox_duration.value()/1000

        self.MW.ui.horizontalSlider_ephys.blockSignals(True)
        self.MW.ui.spinBox_startMin.blockSignals(True)
        self.MW.ui.spinBox_startS.blockSignals(True)
        self.MW.ui.spinBox_startMs.blockSignals(True)
        self.MW.ui.horizontalSlider_ephys.setMaximum(int((self.Ephys.ephys_data.t_stop.magnitude-self.Ephys.ephys_data.t_start.magnitude-self.MW.ui.spinBox_duration.value()/1000)*1000))
        self.MW.ui.horizontalSlider_ephys.setValue(self.time_start*1000) #ms
        time_start_min = int(self.time_start/60)
        time_start_sec = int(self.time_start - time_start_min*60)
        time_start_ms = int((self.time_start - time_start_min*60-time_start_sec)*1000)
        self.MW.ui.spinBox_startMin.setValue(time_start_min) #min
        self.MW.ui.spinBox_startS.setValue(time_start_sec) #sec
        self.MW.ui.spinBox_startMs.setValue(time_start_ms) #ms
        self.MW.ui.horizontalSlider_ephys.blockSignals(False)
        self.MW.ui.spinBox_startMin.blockSignals(False)
        self.MW.ui.spinBox_startS.blockSignals(False)
        self.MW.ui.spinBox_startMs.blockSignals(False)

        self.visualize_data(self.displayed_channels)

    def change_start_end_time_slider(self,val):
        self.MW.ui.spinBox_startMin.blockSignals(True)
        self.MW.ui.spinBox_startS.blockSignals(True)
        self.MW.ui.spinBox_startMs.blockSignals(True)
        time_start_min = int(self.MW.ui.horizontalSlider_ephys.value()/1000/60)
        time_start_sec = int(self.MW.ui.horizontalSlider_ephys.value()/1000 - time_start_min*60)
        time_start_ms = int((self.MW.ui.horizontalSlider_ephys.value()/1000- time_start_min*60-time_start_sec)*1000)
        self.MW.ui.spinBox_startMin.setValue(time_start_min) #min
        self.MW.ui.spinBox_startS.setValue(time_start_sec) #sec
        self.MW.ui.spinBox_startMs.setValue(time_start_ms) #ms
        self.MW.ui.spinBox_startMin.blockSignals(False)
        self.MW.ui.spinBox_startS.blockSignals(False)
        self.MW.ui.spinBox_startMs.blockSignals(False)

        self.time_start = self.MW.ui.spinBox_startMin.value()*60 + self.MW.ui.spinBox_startS.value() + self.MW.ui.spinBox_startMs.value()/1000
        self.time_end = self.time_start + self.MW.ui.spinBox_duration.value()/1000
        self.visualize_data(self.displayed_channels)

    # ------------------------------------------------------------------
    # Event overlay (ripples and theta segments share this machinery; the
    # per-kind wrappers further down are what the buttons connect to)
    # ------------------------------------------------------------------

    def draw_events(self, kind, events, save_path=None):
        """Store detected events of `kind`, save to file, and draw them."""
        self.events[kind] = events
        if save_path is not None:
            self._event_save_path[kind] = save_path
        self._save_events(kind)
        self._refresh_event_overlay(kind)

    def _save_events(self, kind):
        if self._event_save_path[kind] and self.events[kind] is not None:
            np.save(self._event_save_path[kind], self.events[kind])

    def event_at(self, x):
        """The event under time position x as (kind, index), or None.

        When kinds overlap — a ripple sitting inside a theta segment, which is
        the normal case — the narrower one wins, so right-clicking a ripple
        doesn't offer to delete the theta segment around it.
        """
        best = None
        for kind, events in self.events.items():
            if events is None or len(events) == 0:
                continue
            idxs = np.where((events[:, 0] <= x) & (events[:, 1] >= x))[0]
            for idx in idxs:
                span = events[idx, 1] - events[idx, 0]
                if best is None or span < best[0]:
                    best = (span, kind, int(idx))
        return (best[1], best[2]) if best is not None else None

    def delete_event_at(self, kind, x):
        """Delete the event of `kind` that contains time position x."""
        events = self.events[kind]
        if events is None:
            return
        mask = ~((events[:, 0] <= x) & (events[:, 1] >= x))
        self.events[kind] = events[mask]
        self._save_events(kind)
        self._refresh_event_overlay(kind)

    def is_editing_event(self):
        """True while the user is dragging an event's start/end boundaries."""
        return self._editing_region is not None

    def start_edit_event(self, kind, x):
        """Enter edit mode for the event of `kind` containing time x."""
        events = self.events[kind]
        if events is None or self.is_editing_event():
            return
        idxs = np.where((events[:, 0] <= x) & (events[:, 1] >= x))[0]
        if len(idxs) == 0:
            return
        self._begin_edit(kind, int(idxs[0]), is_new=False)

    def add_event(self, kind):
        """Add a new event in the middle of the current view and immediately
        drop into edit mode so the user can drag its start/end into place.
        Cancelling the edit removes the just-added event again."""
        if self.is_editing_event():
            return
        center = (self.time_start + self.time_end) / 2.0
        half = EVENT_STYLES[kind]['half_width']
        new_event = [[center - half, center + half]]
        events = self.events[kind]
        if events is None or len(events) == 0:
            self.events[kind] = np.array(new_event, dtype=float)
        else:
            self.events[kind] = np.vstack([events, new_event])
        self._refresh_event_overlay(kind)
        self._begin_edit(kind, len(self.events[kind]) - 1, is_new=True)

    def _begin_edit(self, kind, event_idx, is_new):
        """Make the region for events[kind][event_idx] draggable and freeze the
        rest of the ephys GUI so a stray pan/zoom can't tear it down mid-edit."""
        region = next(
            (r for r in self._event_items[kind]
             if getattr(r, '_event_idx', None) == event_idx),
            None,
        )
        if region is None:
            return

        # highlight and unlock only the region being edited
        region.setMovable(True)
        region.setBrush(pg.mkBrush(0, 200, 255, 60))
        region.setHoverBrush(pg.mkBrush(0, 200, 255, 90))
        for line in region.lines:
            line.setPen(pg.mkPen(0, 200, 255, 220, width=2))
            line.setHoverPen(pg.mkPen(0, 200, 255, 255, width=3))

        self._editing_region = region
        self._editing_kind = kind
        self._editing_event_idx = event_idx
        self._editing_is_new = is_new
        self._set_nav_controls_enabled(False)

    def finish_edit_event(self, commit=True):
        """Leave edit mode. When commit is True the dragged bounds are written
        back to the event array (and to disk); otherwise the edit is discarded
        (and a freshly-added event is removed again)."""
        region = self._editing_region
        if region is None:
            return
        kind = self._editing_kind
        changed = False
        if commit:
            start, end = sorted(region.getRegion())
            self.events[kind][self._editing_event_idx] = [start, end]
            changed = True
        elif self._editing_is_new:
            # discarding an event that was only just added → drop it again
            self.events[kind] = np.delete(self.events[kind], self._editing_event_idx, axis=0)
            changed = True

        self._editing_region = None
        self._editing_kind = None
        self._editing_event_idx = None
        self._editing_is_new = False
        self._set_nav_controls_enabled(True)
        if changed:
            self._save_events(kind)
        self._refresh_event_overlay()

    def _set_nav_controls_enabled(self, enabled):
        """Enable/disable the ephys navigation widgets so nothing rebuilds the
        plot (and drops the editable region) while an event is being edited."""
        for name in ('spinBox_startMin', 'spinBox_startS', 'spinBox_startMs',
                     'spinBox_duration', 'horizontalSlider_ephys',
                     'pushButton_next_rippl', 'pushButton_prev_rippl',
                     'pushButton_next_theta', 'pushButton_prev_theta',
                     'pushButton_Timenext', 'pushButton_Timeprev',
                     'pushButton_zoomOut', 'pushButton_zoomReset',
                     'pushButton_measurement', 'pushButton_timeline',
                     'pushButton_selectTime'):
            w = getattr(self.MW.ui, name, None)
            if w is not None:
                w.setEnabled(enabled)

    def set_event_visibility(self, kind, visible):
        """Show/hide the overlay regions of one kind."""
        self._events_visible[kind] = bool(visible)
        for item in self._event_items[kind]:
            item.setVisible(self._events_visible[kind])

    def _jump_to_event(self, kind, direction):
        """Center the view on the next (+1) / previous (-1) event of `kind`."""
        events = self.events[kind]
        if events is None or len(events) == 0:
            return

        duration = self.MW.ui.spinBox_duration.value() / 1000
        if kind=='theta':
            start_times = np.sort(events[:, 0])
        else: #rippls
            start_times = np.sort(events[:, 0] + (events[:, 1] - events[:, 0])/2)

        current_center = self.time_start + duration / 2.0
        eps = 1e-6

        if direction > 0:
            cand = start_times[start_times > current_center + eps]
        else:
            cand = start_times[start_times < current_center - eps]
        if len(cand) == 0:
            return  # no event in that direction

        target = cand[0] if direction > 0 else cand[-1]
        self._goto_time(target - duration/2.0)

    # --- ripple wrappers (what the rippl-AI buttons connect to) ---

    def draw_ripple_events(self, events, save_path=None):
        self.draw_events('ripple', events, save_path=save_path)

    def set_ripple_visibility(self, visible):
        self.set_event_visibility('ripple', visible)

    def next_ripple(self):
        self._jump_to_event('ripple', direction=+1)

    def prev_ripple(self):
        self._jump_to_event('ripple', direction=-1)

    def add_ripple(self):
        self.add_event('ripple')

    # --- theta wrappers ---

    def draw_theta_events(self, events, save_path=None):
        self.draw_events('theta', events, save_path=save_path)

    def set_theta_visibility(self, visible):
        self.set_event_visibility('theta', visible)

    def set_theta_cycles(self, cycles):
        """Store the cycle-boundary times (s) for the whole recording and redraw.

        `cycles` covers the full trace; which of its lines are shown is decided at
        draw time from the theta segments as they currently stand, so editing or
        deleting a segment updates the lines with it. None clears them."""
        self.theta_cycles = None if cycles is None else np.sort(np.asarray(cycles, dtype=float))
        self._refresh_theta_cycles()

    def set_theta_cycle_visibility(self, visible):
        self._theta_cycles_visible = bool(visible)
        for item in self._theta_cycle_items:
            item.setVisible(self._theta_cycles_visible)

    def _refresh_theta_cycles(self):
        """Redraw the dotted cycle boundaries for the visible window."""
        plot = self.MW.ui.widget_pgEphys.plot
        for item in self._theta_cycle_items:
            plot.removeItem(item)
        self._theta_cycle_items = []

        cycles = self.theta_cycles
        if cycles is None or len(cycles) == 0:
            return

        lo, hi = np.searchsorted(cycles, [self.time_start, self.time_end])
        times = cycles[lo:hi]

        # only inside the segments that survive in the overlay right now
        events = self.events['theta']
        if events is None or len(events) == 0:
            return
        seg = np.asarray(events, dtype=float).reshape(-1, 2)
        seg = seg[np.argsort(seg[:, 0])]
        idx = np.searchsorted(seg[:, 0], times, side='right') - 1
        times = times[(idx >= 0) & (times <= seg[np.clip(idx, 0, None), 1])]

        if len(times) > MAX_THETA_CYCLE_LINES:
            return  # window too wide for the lines to mean anything

        pen = pg.mkPen(*THETA_CYCLE_PEN, width=2, style=Qt.DotLine)
        for t in times:
            line = pg.InfiniteLine(pos=float(t), angle=90, pen=pen, movable=False)
            line.setVisible(self._theta_cycles_visible)
            plot.addItem(line, ignoreBounds=True)
            self._theta_cycle_items.append(line)

    def next_theta(self):
        self._jump_to_event('theta', direction=+1)

    def prev_theta(self):
        self._jump_to_event('theta', direction=-1)

    def add_theta(self):
        self.add_event('theta')

    def step_time(self, fraction):
        """Shift the ephys window by `fraction` of the current duration.

        Half a window (±0.5) keeps the second half of the old view on screen, so
        nothing crossing the edge is missed while scanning through the trace."""
        duration = self.MW.ui.spinBox_duration.value() / 1000
        self._goto_time(self.time_start + fraction * duration)

    def _goto_time(self, new_start):
        """Move the ephys view so it starts at new_start (seconds), keeping the
        current duration, and sync the spinboxes/slider without retriggering them."""
        duration = self.MW.ui.spinBox_duration.value() / 1000
        min_start = self.Ephys.ephys_data.t_start.magnitude
        max_start = self.Ephys.ephys_data.t_stop.magnitude - duration
        new_start = max(min_start, min(new_start, max_start))

        self.time_start = new_start
        self.time_end = new_start + duration

        widgets = (self.MW.ui.horizontalSlider_ephys, self.MW.ui.spinBox_startMin,
                   self.MW.ui.spinBox_startS, self.MW.ui.spinBox_startMs)
        for w in widgets:
            w.blockSignals(True)
        time_start_min = int(new_start / 60)
        time_start_sec = int(new_start - time_start_min * 60)
        time_start_ms = int((new_start - time_start_min * 60 - time_start_sec) * 1000)
        self.MW.ui.spinBox_startMin.setValue(time_start_min)
        self.MW.ui.spinBox_startS.setValue(time_start_sec)
        self.MW.ui.spinBox_startMs.setValue(time_start_ms)
        self.MW.ui.horizontalSlider_ephys.setValue(int(new_start * 1000))
        for w in widgets:
            w.blockSignals(False)

        self.visualize_data(self.displayed_channels)

    def _refresh_event_overlay(self, kind=None):
        """Rebuild the overlay regions for one kind, or all kinds when kind is None."""
        # never rebuild while an edit is in progress — that would drop the
        # movable region the user is dragging
        if self.is_editing_event():
            return

        plot = self.MW.ui.widget_pgEphys.plot
        t0, t1 = self.time_start, self.time_end

        for k in ([kind] if kind is not None else list(EVENT_STYLES)):
            for item in self._event_items[k]:
                plot.removeItem(item)
            self._event_items[k] = []

            events = self.events[k]
            if events is None or len(events) == 0:
                continue

            style = EVENT_STYLES[k]
            for idx in range(len(events)):
                start, end = events[idx]
                if end < t0 or start > t1:
                    continue
                region = pg.LinearRegionItem(
                    values=(start, end),
                    brush=pg.mkBrush(*style['brush']),
                    pen=pg.mkPen(*style['pen']),
                    movable=False,
                )
                region._event_idx = idx  # map back to events[k] for editing
                region.setVisible(self._events_visible[k])
                plot.addItem(region)
                self._event_items[k].append(region)

        if kind is None or kind == 'theta':
            self._refresh_theta_cycles()

    def highlight_channel(self,ch_idx):
        if self.ephys_lines[ch_idx] is None:
            return
        pen_current = self.ephys_lines[ch_idx].opts['pen']

        if pen_current.widthF() == 3.0:
            return  # already highlighted

        # reset all lines to default
        for idx, line in self.ephys_lines.items():
            if line is None:
                continue
            current_pen = line.opts['pen']
            current_pen.setWidthF(1.0)
            line.setPen(current_pen)

        # highlight clicked line
        current_pen = self.ephys_lines[ch_idx].opts['pen']
        current_pen.setWidthF(3.0)
        self.ephys_lines[ch_idx].setPen(current_pen)

        self.Vis3D.table_excel.selectRow(ch_idx)

        self.ch_highlight = ch_idx

        channel_id = self.Ephys.ephys_data.all_channels[ch_idx]

        # mirror the highlight onto the spike raster and clustering
        ruster = getattr(self, 'spike_ruster', None)
        if ruster is not None:
            ruster.set_highlight(channel_id)
        self.Ephys.set_highlight_clustering(channel_id)

        # ... and onto the CSD map, where the channel's LFP trace turns white
        csd = getattr(self, 'csd_widget', None)
        if csd is not None:
            csd.set_highlight(channel_id)

        # ... and onto the all-channel wavelet map, which marks the channel's row
        spec = getattr(self, 'channel_spectrogram', None)
        if spec is not None:
            spec.set_highlight(channel_id)

        # the spectrograms follow the highlighted channel
        specs = [s for s in getattr(self, 'spectrograms', []) if s.channel != channel_id]
        if specs:
            for spec in specs:
                spec.set_channel(channel_id)
            self.update_spectrogram()



