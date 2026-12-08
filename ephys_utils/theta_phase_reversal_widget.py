# This Python file uses the following encoding: utf-8
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QScrollBar

from gui_utils.busy_overlay import BusyOverlay
from gui_utils.busy_worker import BusyWorker, stop_worker

from ephys_utils.theta_detection import get_theta_phase, theta_cycle_starts


class ThetaPhaseReversalWidget(QWidget):
    """Theta phase across channels: one row per channel, one column per
    theta cycle (cycle boundaries from a reference channel), each cell a
    small arrow -- its angle is that channel's own instantaneous theta phase
    at that cycle's shared reference instant (the reference channel's own
    trough), relative to the reference channel's phase there (which is ~180
    deg by construction, i.e. "relative to PyL", matching how Fig. 4c of the
    MRID paper, nature.com/articles/s41467-026-71887-x/figures/4, describes
    its own "theta ... phase shifts ... relative to PyL" panel). Flat
    (0 deg) means in phase with the reference; the arrow rotates smoothly
    with depth as real inter-channel phase lag/travel time accumulates, and
    continues rotating past +-180 right at a genuine phase reversal -- a
    traveling wave read off directly as rotation, not a binary flip.
    Arrows are fixed-size screen-space glyphs (pg.ArrowItem), not drawn from
    the raw waveform's own (often tiny, washed out once there are dozens of
    channels) amplitude -- so the rotation stays legible regardless of how
    many channels are on screen.

    Current-window mode draws only the cycles that overlap the window on
    screen. The matched bout (VisualisationEphys.events['theta'], the green
    overlay on the raw trace) is still filtered as a whole so the phases are
    accurate at the window's edges, but just the window's cycles are shown.
    Entire-detection mode draws every cycle of every bout, paged with a
    scrollbar. No stored events means detection hasn't been run yet
    (NOT_RUN_TEXT); no theta overlapping the window means NO_THETA_TEXT.

    Y axis: real channel ids (not renumbered relative to pyl), ordered by
    depth. A plain horizontal line at the pyramidal-layer row is drawn under
    everything as a flat reference to judge every other row's rotation against.

    Row colours: red is the pyramidal layer resolved the normal way
    (Visualisation3D.get_pyl_channel -- Excel DWI marker, else the LFP
    ripple-band fallback), blue is the channel this widget itself finds by
    looking for where each channel's theta cycle shape stops correlating with
    the pyl row's and starts anti-correlating -- i.e. where the ~180 degree
    phase flip actually happens in this window, which need not be the same
    channel as the ground truth and is the whole point of plotting both. The
    paper figure also marks a third row (its ripple-band/180 Hz reference
    channel) in black; this widget has no equivalent channel selection built
    yet, so that third row isn't drawn.
    """

    BIT_TO_UV = 0.195
    F_THETA = (6, 10)
    PAD_SECONDS = 2.0      # filtfilt settling margin on each side, see _compute
    PAGE_CYCLES = 40       # columns shown at once in the entire-detection view
    MAX_CYCLES = 200       # cap on columns drawn, keeps very long windows responsive

    PYL_COLOUR = 'r'
    FLIP_COLOUR = (60, 140, 255)   # blue, brightened to read on black
    TRACE_COLOUR = 'w'
    REF_LINE_PEN = (150, 150, 150)
    ARROW_KW = dict(headLen=10, tipAngle=28, tailLen=10, pxMode=True)
    NO_THETA_TEXT = "No theta detected in this window"
    NOT_RUN_TEXT = "Run Detect Theta first"

    # True while the entire-detection summary is computing on a worker thread
    busyChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending = None   # update_view args deferred while this tab is hidden
        self._trace_items = []
        self._message_item = None   # e.g. "No theta detected", see _show_message
        self._ref_line = None   # horizontal guide at row 0, see _apply
        self._worker = None
        self._busy_overlay = None
        self._rerun = None   # compute args requested while a worker was in flight
        self.whole_recording = False   # False: bout under the window; True: every detected bout pooled

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.plot_widget = pg.PlotWidget(background='k')
        self.plot = self.plot_widget.getPlotItem()
        self.plot.setLabel('bottom', 'Θ Period Time', units='ms')
        self.plot.setLabel('left', 'Channel')
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        vb = self.plot.getViewBox()
        vb.setMenuEnabled(False)
        vb.invertY(True)   # surface (negative offset) on top, like the CSD/ephys plots
        layout.addWidget(self.plot_widget)
        self._result = None
        self._scroll = QScrollBar(Qt.Horizontal)
        self._scroll.setVisible(False)
        self._scroll.valueChanged.connect(self._on_scroll)
        layout.addWidget(self._scroll)

    # ------------------------------------------------------------------

    def showEvent(self, event):
        """Render the window that was requested while this tab was hidden."""
        super().showEvent(event)
        if self._pending is not None:
            args, kwargs = self._pending
            self._pending = None
            self.update_view(*args, **kwargs)

    def set_whole_recording(self, enabled):
        """Switch between the bout under the current window (False) and a
        pooled summary of every detected bout (True). Caller redraws."""
        self.whole_recording = bool(enabled)
        self._pending = None

    def teardown(self):
        """Detach the entire-detection worker, if one is running."""
        stop_worker(self._worker)
        self._worker = None
        self._rerun = None

    def update_view(self, lfp_memmap, lfp_sample_rate, t_start, t_end,
                    active_channels, ele_pos_1d=None, pyl_channel=None,
                    theta_events=None, force=False):
        """Recompute the per-channel theta cycles and redraw the phase-reversal
        weave.

        Parameters
        ----------
        lfp_memmap : (n_channels, n_samples) int16 memmap
        lfp_sample_rate : int
        t_start, t_end : float  seconds
        active_channels : list[int]  channel IDs to include (same set as the CSD/
            all-channels-spectrogram tabs -- see VisualisationEphys._csd_inputs)
        ele_pos_1d : (n_active, 1) float array in mm, or None for uniform spacing/
            input order (same convention as CSDWidget)
        pyl_channel : int or None  channel id of the ground-truth pyramidal layer
            (Visualisation3D.get_pyl_channel()); row 0 if it's among active_channels,
            else the middle row
        theta_events : (N, 2) array or None  the SAME detected-theta segments
            (absolute recording seconds) already drawn as the green overlay
            on the raw trace (VisualisationEphys.events['theta']) -- this
            widget only draws cycles that fall inside one of them, so it
            never disagrees with what's already on screen. None/empty means
            detection hasn't been run yet, not "no theta anywhere".
        force : bypasses the hidden-tab defer below, like CSDWidget.update_view
        """
        if not force and not self.isVisible():
            self._pending = ((lfp_memmap, lfp_sample_rate, t_start, t_end, active_channels),
                              {'ele_pos_1d': ele_pos_1d, 'pyl_channel': pyl_channel,
                               'theta_events': theta_events})
            return
        self._pending = None

        if lfp_memmap is None or len(active_channels) < 2 or t_end <= t_start:
            self._clear()
            return

        if theta_events is None or len(theta_events) == 0:
            self._show_message(self.NOT_RUN_TEXT)
            return

        fs = float(lfp_sample_rate)
        n_samples = lfp_memmap.shape[1]
        s0 = max(0, int(t_start * fs))
        s1 = min(n_samples, int(t_end * fs))
        if s1 - s0 < 10:
            self._clear()
            return

        args = (lfp_memmap, fs, n_samples, active_channels, ele_pos_1d,
                pyl_channel, theta_events, s0, s1)
        if self.whole_recording:
            # pooling every detected bout can take a while: run it off the GUI thread
            self._run_compute_async(args)
            return

        result = self._compute(*args)
        self._finish(result)

    def _finish(self, result):
        if result is None:
            self._clear()
            return
        if result.get('no_theta'):
            self._show_message(self.NO_THETA_TEXT)
            return
        self._apply(result)

    def _run_compute_async(self, args):
        if self._worker is not None and self._worker.isRunning():
            self._rerun = args   # latest request wins once the current run ends
            return
        self._rerun = None
        if self._busy_overlay is None:
            self._busy_overlay = BusyOverlay(self, "Pooling every detected theta bout, please wait…")
        self._busy_overlay.setGeometry(self.rect())
        self._busy_overlay.raise_()
        self._busy_overlay.show()
        self.busyChanged.emit(True)

        self._worker_out = {}

        def work():
            self._worker_out['result'] = self._compute(*args)

        self._worker = BusyWorker(work, self)
        # bound methods (not lambdas) so Qt queues them onto the GUI thread
        self._worker.done.connect(self._on_worker_done, Qt.QueuedConnection)
        self._worker.failed.connect(self._on_worker_failed, Qt.QueuedConnection)
        self._worker.start()

    def _end_busy(self):
        if self._busy_overlay is not None:
            self._busy_overlay.hide()
        self.busyChanged.emit(False)

    def _on_worker_done(self):
        result = self._worker_out.get('result')
        self._end_busy()
        if self._rerun is not None or not self.whole_recording:
            # superseded (new window, or the user switched back): drop this result
            args, self._rerun = self._rerun, None
            if args is not None and self.whole_recording:
                self._run_compute_async(args)
            return
        self._finish(result)

    def _on_worker_failed(self, tb):
        self._end_busy()
        self._rerun = None
        self._clear()
        print(f"ThetaPhaseReversalWidget: entire-detection computation failed: {tb}", flush=True)

    # ------------------------------------------------------------------

    def _compute(self, lfp_memmap, fs, n_samples_total, active_channels, ele_pos_1d,
                pyl_channel, theta_events, s0, s1):
        channel_ids = np.asarray(active_channels)

        # same depth ordering as CSDWidget/_csd_inputs: sort by ele_pos_1d when
        # given (surface = smallest value), else trust the caller's order
        if ele_pos_1d is not None and np.asarray(ele_pos_1d).shape[0] == len(active_channels):
            depth = np.asarray(ele_pos_1d, dtype=float).reshape(-1)
        else:
            depth = np.arange(len(active_channels), dtype=float)
        order = np.argsort(depth)
        channel_ids = channel_ids[order]

        # pyl row: the ground-truth channel if it's on screen, else the middle row
        if pyl_channel is not None and pyl_channel in channel_ids.tolist():
            ref_idx = int(np.where(channel_ids == pyl_channel)[0][0])
        else:
            ref_idx = len(channel_ids) // 2

        # which detected theta bout (the SAME green-highlighted events, not a
        # fresh re-detection) the window the user is looking at overlaps --
        # only used to pick WHICH bout; its own full [start, end] (not the
        # display window's) is what everything below actually runs on, so
        # the whole bout is shown regardless of how much of it is currently
        # scrolled into view. No overlap means nothing here is real theta by
        # the app's own detection, so bail out -- see update_view's
        # 'no_theta' branch.
        if self.whole_recording:
            return self._compute_entire(lfp_memmap, fs, n_samples_total, channel_ids,
                                        ref_idx, theta_events)

        disp_start, disp_end = s0 / fs, s1 / fs
        best_overlap, best_window = 0.0, None
        for w0, w1 in theta_events:
            overlap = min(w1, disp_end) - max(w0, disp_start)
            if overlap > best_overlap:
                best_overlap, best_window = overlap, (w0, w1)
        if best_window is None:
            return {'no_theta': True}

        s0 = max(0, int(round(best_window[0] * fs)))
        s1 = min(n_samples_total, int(round(best_window[1] * fs)))
        if s1 - s0 < 10:
            return {'no_theta': True}

        theta_phase, theta_lfp, cycle_starts = self._bout_phase(
            lfp_memmap, fs, n_samples_total, channel_ids, ref_idx, s0, s1)
        if cycle_starts is None:
            return {'no_theta': True}
        # only the cycles that overlap the window the user is looking at
        # (cycle_starts are relative to the bout start; s0 is the bout start)
        bout_t0 = s0 / fs
        k_all = np.arange(len(cycle_starts) - 1)
        in_win = ((bout_t0 + cycle_starts[1:] > disp_start) &
                  (bout_t0 + cycle_starts[:-1] < disp_end))
        if not in_win.any():
            return {'no_theta': True}
        k_first, k_last = k_all[in_win][0], k_all[in_win][-1]
        cycle_starts = cycle_starts[k_first:k_last + 2][:self.MAX_CYCLES + 1]
        period_ms = float(np.median(np.diff(cycle_starts))) * 1000.0
        if period_ms <= 0:
            return {'no_theta': True}

        # detected 180-degree flip channel: the first row, scanning away from
        # ref_idx on either side, whose theta waveform anti-correlates with the
        # ref row's over this whole window (sign flip of the Pearson r) --
        # i.e. where the phase reversal actually sits in THIS data, which need
        # not match the ground-truth row above
        ref_wave = theta_lfp[:, ref_idx]
        flip_idx = None
        for direction in (-1, 1):
            i = ref_idx + direction
            while 0 <= i < theta_lfp.shape[1]:
                r = np.corrcoef(theta_lfp[:, i], ref_wave)[0, 1]
                if np.isfinite(r) and r < 0:
                    flip_idx = i
                    break
                i += direction

        n_cycles = len(cycle_starts) - 1
        n_ch = theta_lfp.shape[1]

        # one relative-phase angle per (channel, cycle) -- each channel's own
        # instantaneous theta phase at the cycle's shared reference instant
        # (the reference channel's own trough), minus the reference
        # channel's phase there. Degrees, in (-180, 180]; 0 = in phase with
        # the reference. See the class docstring.
        angles = np.full((n_ch, n_cycles), np.nan)
        for k in range(n_cycles):
            i0 = int(round(cycle_starts[k] * fs))
            if i0 < 0 or i0 >= theta_phase.shape[0]:
                continue
            phase_ref = theta_phase[i0, ref_idx]
            rel = theta_phase[i0, :] - phase_ref
            angles[:, k] = (rel + 180.0) % 360.0 - 180.0

        # one column per reference cycle, each labelled by ITS OWN measured
        # period -- consecutive cycles rarely match exactly (see paper figure)
        column_width_ms = period_ms
        column_period_ms = [(cycle_starts[k + 1] - cycle_starts[k]) * 1000.0 for k in range(n_cycles)]

        return dict(channel_ids=channel_ids, ref_idx=ref_idx, flip_idx=flip_idx,
                    angles=angles, n_cycles=n_cycles,
                    column_width_ms=column_width_ms, column_period_ms=column_period_ms)

    def _bout_phase(self, lfp_memmap, fs, n_samples_total, channel_ids, ref_idx, s0, s1):
        """Theta phase/LFP of every channel over [s0, s1) plus the reference
        channel's cycle starts (s). cycle_starts is None if < 2 cycles."""
        # the order-40 zero-phase bandpass needs real settling room; filter
        # extra context on each side and crop back to the bout
        pad = int(round(self.PAD_SECONDS * fs))
        s0_pad = max(0, s0 - pad)
        s1_pad = min(n_samples_total, s1 + pad)
        data = (lfp_memmap[channel_ids, s0_pad:s1_pad].T.astype(np.float32) * self.BIT_TO_UV)
        theta_phase, theta_lfp = get_theta_phase(data, fs, f_theta=self.F_THETA)
        crop0 = s0 - s0_pad
        crop1 = crop0 + (s1 - s0)
        theta_phase = theta_phase[crop0:crop1]
        theta_lfp = theta_lfp[crop0:crop1]
        cycle_starts = theta_cycle_starts(theta_phase, fs, sel_channel_idx=ref_idx)
        if len(cycle_starts) < 2:
            return theta_phase, theta_lfp, None
        return theta_phase, theta_lfp, cycle_starts

    @staticmethod
    def _cycle_angles(theta_phase, cycle_starts, fs, ref_idx):
        """(n_ch, n_cycles) relative phase in degrees, (-180, 180]."""
        n_cycles = len(cycle_starts) - 1
        angles = np.full((theta_phase.shape[1], n_cycles), np.nan)
        for k in range(n_cycles):
            i0 = int(round(cycle_starts[k] * fs))
            if i0 < 0 or i0 >= theta_phase.shape[0]:
                continue
            rel = theta_phase[i0, :] - theta_phase[i0, ref_idx]
            angles[:, k] = (rel + 180.0) % 360.0 - 180.0
        return angles

    def _compute_entire(self, lfp_memmap, fs, n_samples_total, channel_ids, ref_idx,
                        theta_events):
        """Every cycle of every detected bout, in recording order, one column
        per cycle (browsed page by page with the scrollbar, see _apply). The
        flip channel comes from the waveforms' correlation sign, accumulated
        per bout."""
        n_ch = len(channel_ids)
        angle_blocks = []
        periods = []
        corr_sum = np.zeros(n_ch)
        n_corr = 0
        for w0, w1 in theta_events:
            s0 = max(0, int(round(w0 * fs)))
            s1 = min(n_samples_total, int(round(w1 * fs)))
            if s1 - s0 < 10:
                continue
            theta_phase, theta_lfp, cs = self._bout_phase(
                lfp_memmap, fs, n_samples_total, channel_ids, ref_idx, s0, s1)
            if cs is None:
                continue
            angle_blocks.append(self._cycle_angles(theta_phase, cs, fs, ref_idx))
            periods.extend(np.diff(cs).tolist())
            ref_wave = theta_lfp[:, ref_idx]
            for i in range(n_ch):
                r = np.corrcoef(theta_lfp[:, i], ref_wave)[0, 1]
                if np.isfinite(r):
                    corr_sum[i] += r * len(ref_wave)
            n_corr += len(ref_wave)
        if not angle_blocks or not periods:
            return {'no_theta': True}
        angles = np.concatenate(angle_blocks, axis=1)
        periods_ms = [p * 1000.0 for p in periods]
        flip_idx = None
        if n_corr:
            corr = corr_sum / n_corr
            for direction in (-1, 1):
                i = ref_idx + direction
                while 0 <= i < n_ch:
                    if corr[i] < 0:
                        flip_idx = i
                        break
                    i += direction
                if flip_idx is not None:
                    break
        return dict(channel_ids=channel_ids, ref_idx=ref_idx, flip_idx=flip_idx,
                    angles=angles, n_cycles=angles.shape[1],
                    column_width_ms=float(np.median(periods_ms)),
                    column_period_ms=periods_ms, paged=True)

    def _apply(self, result):
        """Store the result and draw it. A 'paged' result (entire detection)
        can hold thousands of cycles: only PAGE_CYCLES columns are drawn at a
        time and the scrollbar moves from cycle to cycle."""
        self._result = result
        total = result['n_cycles']
        paged = bool(result.get('paged')) and total > self.PAGE_CYCLES
        self._scroll.blockSignals(True)
        self._scroll.setRange(0, max(0, total - self.PAGE_CYCLES) if paged else 0)
        self._scroll.setPageStep(self.PAGE_CYCLES)
        self._scroll.setValue(0)
        self._scroll.blockSignals(False)
        self._scroll.setVisible(paged)
        self._draw_page(0)

    def _on_scroll(self, first):
        if getattr(self, '_result', None) is not None:
            self._draw_page(first)

    def _draw_page(self, first):
        result = self._result
        channel_ids = result['channel_ids']
        ref_idx = result['ref_idx']
        flip_idx = result['flip_idx']
        total = result['n_cycles']
        paged = bool(result.get('paged')) and total > self.PAGE_CYCLES
        last = min(total, first + self.PAGE_CYCLES) if paged else total
        angles = result['angles'][:, first:last]
        n_cycles = last - first
        column_width_ms = result['column_width_ms']
        column_period_ms = result['column_period_ms'][first:last]
        n_ch = len(channel_ids)

        self._clear_message()
        self._clear_traces()

        # flat reference at row 0, under everything else, so every arrow's
        # rotation away from it is easy to judge at a glance
        if self._ref_line is None:
            self._ref_line = pg.InfiniteLine(angle=0, pos=0, pen=pg.mkPen(self.REF_LINE_PEN, width=1))
            self.plot.addItem(self._ref_line)
        else:
            self._ref_line.setPos(0)
            if self._ref_line not in self.plot.items:
                self.plot.addItem(self._ref_line)

        for ch in range(n_ch):
            row = ch - ref_idx
            if ch == ref_idx:
                colour = self.PYL_COLOUR
            elif ch == flip_idx:
                colour = self.FLIP_COLOUR
            else:
                colour = self.TRACE_COLOUR
            for k in range(n_cycles):
                angle = angles[ch, k]
                if not np.isfinite(angle):
                    continue
                x = (k + 0.5) * column_width_ms
                # pg.ArrowItem's own angle=0 points left; this is a phase
                # angle (0 = in phase with the reference, pointing right/flat)
                # so it needs the opposite sign to read the right way round
                arrow = pg.ArrowItem(angle=180.0 - angle, pen=pg.mkPen(colour),
                                     brush=pg.mkBrush(colour), **self.ARROW_KW)
                arrow.setPos(x, row)
                self.plot.addItem(arrow)
                self._trace_items.append(arrow)

        rows = np.arange(n_ch) - ref_idx
        self.plot.getAxis('left').setTicks(
            [[(float(row), str(int(cid))) for row, cid in zip(rows, channel_ids)]])

        # "0" at the very start, then each column's own measured period at
        # its right edge -- matching the paper figure's "0  137  131  125 ..."
        self.plot.setLabel('bottom', f'Θ Period Time (cycles {first + 1}–{last} of {total})'
                           if paged else 'Θ Period Time', units='ms')
        bottom_ticks = [(0.0, '0')]
        for k in range(n_cycles):
            bottom_ticks.append(((k + 1) * column_width_ms, str(int(round(column_period_ms[k])))))
        self.plot.getAxis('bottom').setTicks([bottom_ticks])

        vb = self.plot.getViewBox()
        vb.disableAutoRange()
        vb.setLimits(xMin=0, xMax=n_cycles * column_width_ms)
        self.plot.setXRange(0, n_cycles * column_width_ms, padding=0)
        self.plot.setYRange(rows.min() - 0.6, rows.max() + 0.6, padding=0)

    def _clear(self):
        self._result = None
        self._scroll.setVisible(False)
        self._clear_message()
        self._clear_traces()
        self.plot.getAxis('left').setTicks(None)
        self.plot.getAxis('bottom').setTicks(None)

    def _clear_traces(self):
        for item in self._trace_items:
            self.plot.removeItem(item)
        self._trace_items = []
        if self._ref_line is not None and self._ref_line in self.plot.items:
            self.plot.removeItem(self._ref_line)

    def _show_message(self, text):
        """Centred placeholder text (e.g. no theta bout in the current
        window) instead of a plot that would otherwise just be empty or,
        worse, full of dashes cut from pure noise."""
        self._result = None
        self._scroll.setVisible(False)
        self._clear_traces()
        self.plot.getAxis('left').setTicks(None)
        self.plot.getAxis('bottom').setTicks(None)
        vb = self.plot.getViewBox()
        vb.setLimits(xMin=None, xMax=None)
        vb.enableAutoRange()
        if self._message_item is None:
            self._message_item = pg.TextItem(text, color='w', anchor=(0.5, 0.5))
            self.plot.addItem(self._message_item, ignoreBounds=True)
        else:
            self._message_item.setText(text)
        self._message_item.setPos(0, 0)
        vb.setRange(xRange=(-1, 1), yRange=(-1, 1), padding=0)

    def _clear_message(self):
        if self._message_item is not None:
            self.plot.removeItem(self._message_item)
            self._message_item = None
