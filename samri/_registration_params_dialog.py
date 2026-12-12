# This Python file uses the following encoding: utf-8
"""Qt side of samri/registration_params.py -- see that module's docstring."""
import copy

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QCheckBox, QComboBox, QDialog,
    QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from samri import registration_params as rp


def _double(value, lo, hi, decimals, step):
    sb = QDoubleSpinBox()
    sb.setRange(lo, hi)
    sb.setDecimals(decimals)
    sb.setSingleStep(step)
    sb.setValue(float(value))
    return sb


class _StageForm(QWidget):
    """Every antsRegistration parameter of one stage."""

    def __init__(self, key, params, parent=None):
        super().__init__(parent)
        self.key = key
        form = QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        name = rp._BY_KEY[key][2]
        form.addRow(QLabel(f"<b>--transform {name}[ … ]</b>"))
        self.tp = []
        for label, cast, value in zip(rp.transform_param_names(key),
                                      rp.transform_param_types(key),
                                      params['transform_parameters']):
            if cast is int:
                sb = QSpinBox()
                sb.setRange(0, 1000)
                sb.setValue(int(value))
            else:
                sb = _double(value, 0, 1000, 4, 0.05)
            self.tp.append(sb)
            form.addRow(label, sb)

        form.addRow(QLabel("<b>--metric</b>"))
        self.metric_combo = QComboBox()
        self.metric_combo.addItems(rp.METRICS)
        self.metric_combo.setCurrentText(params['metric'])
        form.addRow("Metric", self.metric_combo)
        self.metric_weight = _double(params['metric_weight'], 0, 100, 3, 0.1)
        form.addRow("Metric weight", self.metric_weight)
        self.bins = QSpinBox()
        self.bins.setRange(1, 1024)
        self.bins.setValue(int(params['radius_or_number_of_bins']))
        self.bins_label = QLabel()
        form.addRow(self.bins_label, self.bins)
        self.sampling = QComboBox()
        self.sampling.addItems(rp.SAMPLING_STRATEGIES)
        self.sampling.setCurrentText(params['sampling_strategy'] or "None")
        form.addRow("Sampling strategy", self.sampling)
        self.sampling_pct = _double(params['sampling_percentage'], 0.01, 1.0, 2, 0.05)
        form.addRow("Sampling percentage", self.sampling_pct)
        self.metric_combo.currentTextChanged.connect(self._update_bins_label)
        self._update_bins_label(self.metric_combo.currentText())

        form.addRow(QLabel("<b>--convergence / --shrink-factors / --smoothing-sigmas</b>"))
        self.iterations = QLineEdit(rp._fmt_levels(params['number_of_iterations']))
        self.iterations.setToolTip("Iterations per resolution level, coarse to fine, e.g. 1000x500x250x100")
        form.addRow("Iterations per level", self.iterations)
        self.conv_threshold = QLineEdit(f"{params['convergence_threshold']:g}")
        self.conv_threshold.setToolTip("e.g. 1e-6")
        form.addRow("Convergence threshold", self.conv_threshold)
        self.conv_window = QSpinBox()
        self.conv_window.setRange(1, 1000)
        self.conv_window.setValue(int(params['convergence_window_size']))
        form.addRow("Convergence window size", self.conv_window)
        self.shrink = QLineEdit(rp._fmt_levels(params['shrink_factors']))
        self.shrink.setToolTip("Downsampling factor per level, e.g. 8x4x2x1")
        form.addRow("Shrink factors", self.shrink)
        self.sigmas = QLineEdit(rp._fmt_levels(params['smoothing_sigmas']))
        self.sigmas.setToolTip("Gaussian smoothing per level, e.g. 3x2x1x0")
        form.addRow("Smoothing sigmas", self.sigmas)
        self.sigma_units = QComboBox()
        self.sigma_units.addItems(rp.SIGMA_UNITS)
        self.sigma_units.setCurrentText(params['sigma_units'])
        form.addRow("Sigma units", self.sigma_units)

        self.hist = QCheckBox("Use histogram matching")
        self.hist.setChecked(bool(params['use_histogram_matching']))
        self.hist.setToolTip("Turn off when the subject scan and atlas have different contrasts.")
        form.addRow(self.hist)
        self._learning_rate_once = bool(params.get('use_estimate_learning_rate_once', False))

    def _update_bins_label(self, metric):
        self.bins_label.setText("Radius (vox)" if metric == "CC" else "Number of bins")

    def values(self):
        """The edited params, or raise ValueError with a readable message."""
        label = rp.stage_label(self.key)
        try:
            iterations = rp._parse_levels(self.iterations.text(), int)
            shrink = rp._parse_levels(self.shrink.text(), int)
            sigmas = rp._parse_levels(self.sigmas.text(), float)
        except ValueError:
            raise ValueError(f"{label}: levels must be numbers separated by 'x', e.g. 8x4x2x1.")
        if not iterations:
            raise ValueError(f"{label}: enter at least one iteration level.")
        try:
            threshold = float(self.conv_threshold.text())
        except ValueError:
            raise ValueError(f"{label}: convergence threshold must be a number, e.g. 1e-6.")
        return {
            'transforms': rp._BY_KEY[self.key][2],
            'transform_parameters': [sb.value() for sb in self.tp],
            'number_of_iterations': iterations,
            'metric': self.metric_combo.currentText(),
            'metric_weight': self.metric_weight.value(),
            'radius_or_number_of_bins': self.bins.value(),
            'sampling_strategy': self.sampling.currentText(),
            'sampling_percentage': self.sampling_pct.value(),
            'convergence_threshold': threshold,
            'convergence_window_size': self.conv_window.value(),
            'smoothing_sigmas': sigmas,
            'sigma_units': self.sigma_units.currentText(),
            'shrink_factors': shrink,
            'use_estimate_learning_rate_once': self._learning_rate_once,
            'use_histogram_matching': self.hist.isChecked(),
        }


class _Dialog(QDialog):
    def __init__(self, parent, elastic=True, presurgery=False):
        super().__init__(parent)
        self.setWindowTitle("Atlas Registration Parameters (ANTs)")
        self._defaults = rp.default_config(elastic, presurgery)
        self.saved_config = None    # set on Save
        self.was_reset = False      # set on Reset to Defaults
        config = rp.load_config() or copy.deepcopy(self._defaults)

        root = QVBoxLayout(self)
        intro = QLabel(
            "Tick the stages to run and number them in the order they should run. "
            "Select a stage to edit its parameters. These are passed to "
            "<i>antsRegistration</i> as one stage each.")
        intro.setWordWrap(True)
        root.addWidget(intro)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        # -- stages: [x] name   [order]   (o) edit ----------------------------
        stages_box = QGroupBox("Stages")
        grid = QGridLayout(stages_box)
        grid.addWidget(QLabel("<b>Stage</b>"), 0, 0)
        grid.addWidget(QLabel("<b>Order</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Edit</b>"), 0, 2)
        self.enable = {}
        self.order = {}
        self.forms = {}
        self.pages = QStackedWidget()
        self.edit_group = QButtonGroup(self)
        self._syncing = False
        for row, stage in enumerate(config['stages'], start=1):
            key = stage['key']
            cb = QCheckBox(rp.stage_label(key))
            cb.setChecked(stage['enabled'])
            sb = QSpinBox()
            sb.setRange(1, len(rp.STAGE_KEYS))
            sb.setButtonSymbols(QAbstractSpinBox.UpDownArrows)
            sb.setValue(max(1, stage['order']))
            sb.setProperty('prev', sb.value())
            radio = QRadioButton()
            self.edit_group.addButton(radio, row - 1)
            form = _StageForm(key, stage['params'])
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setWidget(form)
            self.pages.addWidget(scroll)
            grid.addWidget(cb, row, 0)
            grid.addWidget(sb, row, 1)
            grid.addWidget(radio, row, 2, Qt.AlignCenter)
            self.enable[key], self.order[key], self.forms[key] = cb, sb, form
            cb.toggled.connect(lambda on, k=key: self._on_enabled(k, on))
            sb.valueChanged.connect(lambda v, k=key: self._on_order(k, v))
        grid.setRowStretch(len(config['stages']) + 1, 1)
        self.edit_group.idToggled.connect(
            lambda i, on: on and self._show_stage(i))
        body.addWidget(stages_box)

        self.params_box = QGroupBox()
        pv = QVBoxLayout(self.params_box)
        pv.addWidget(self.pages)
        body.addWidget(self.params_box, 1)

        # -- global options -----------------------------------------------
        g = config['globals']
        globals_box = QGroupBox("All stages")
        gf = QHBoxLayout(globals_box)
        self.init_transform = QComboBox()
        for value, text in rp.INITIAL_TRANSFORMS:
            self.init_transform.addItem(text, value)
        self.init_transform.setCurrentIndex(
            max(0, self.init_transform.findData(g['initial_moving_transform_com'])))
        self.init_transform.setToolTip("--initial-moving-transform: how the scan is pre-aligned to the atlas")
        self.win_lo = _double(g['winsorize_lower_quantile'], 0, 1, 3, 0.005)
        self.win_hi = _double(g['winsorize_upper_quantile'], 0, 1, 3, 0.005)
        for w in (self.win_lo, self.win_hi):
            w.setToolTip("--winsorize-image-intensities: clip intensity outliers before registering")
        self.use_float = QCheckBox("Single precision (--float)")
        self.use_float.setChecked(bool(g['use_float']))
        gf.addWidget(QLabel("Initial alignment"))
        gf.addWidget(self.init_transform)
        gf.addSpacing(12)
        gf.addWidget(QLabel("Winsorize quantiles"))
        gf.addWidget(self.win_lo)
        gf.addWidget(self.win_hi)
        gf.addSpacing(12)
        gf.addWidget(self.use_float)
        gf.addStretch(1)
        root.addWidget(globals_box)

        # -- command preview ----------------------------------------------
        preview_row = QHBoxLayout()
        self.summary_label = QLabel()
        preview_row.addWidget(self.summary_label, 1)
        preview_btn = QPushButton("Preview Command")
        preview_btn.clicked.connect(self._preview)
        preview_row.addWidget(preview_btn)
        root.addLayout(preview_row)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(110)
        mono = QFont("Menlo")
        mono.setStyleHint(QFont.Monospace)
        mono.setPointSize(10)
        self.preview.setFont(mono)
        self.preview.setPlaceholderText("Click Preview Command to see the antsRegistration call.")
        root.addWidget(self.preview)

        buttons = QDialogButtonBox()
        reset = buttons.addButton("Reset to Defaults", QDialogButtonBox.ResetRole)
        buttons.addButton(QDialogButtonBox.Cancel)
        buttons.addButton(QDialogButtonBox.Save)
        reset.clicked.connect(self._reset)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        first = next((i for i, s in enumerate(config['stages']) if s['enabled']), 0)
        self.edit_group.button(first).setChecked(True)
        self._show_stage(first)
        self._refresh()
        self.resize(1100, 760)

    # -- order bookkeeping: enabled stages always numbered 1..n, unique ------

    def _enabled_keys_in_order(self):
        keys = [k for k in rp.STAGE_KEYS if self.enable[k].isChecked()]
        return sorted(keys, key=lambda k: self.order[k].value())

    def _renumber(self, keys):
        self._syncing = True
        # raise the limit first, or a newly enabled last stage gets clamped
        for sb in self.order.values():
            sb.setMaximum(max(1, len(keys)))
        for i, k in enumerate(keys, start=1):
            self.order[k].setValue(i)
            self.order[k].setProperty('prev', i)
        self._syncing = False

    def _on_enabled(self, key, on):
        keys = [k for k in self._enabled_keys_in_order() if k != key]
        if on:
            keys.append(key)        # newly enabled stage goes last
        self._renumber(keys)
        self._refresh()

    def _on_order(self, key, value):
        if self._syncing:
            return
        prev = self.order[key].property('prev')
        # swap with whichever enabled stage held this number
        for other in rp.STAGE_KEYS:
            if other != key and self.enable[other].isChecked() and self.order[other].value() == value:
                self._syncing = True
                self.order[other].setValue(prev)
                self.order[other].setProperty('prev', prev)
                self._syncing = False
        self.order[key].setProperty('prev', value)
        self._renumber(self._enabled_keys_in_order())
        self._refresh()

    def _show_stage(self, index):
        self.pages.setCurrentIndex(index)
        key = rp.STAGE_KEYS[index]
        self.params_box.setTitle(f"{rp.stage_label(key)} parameters")
        self._refresh()

    def _refresh(self):
        n = sum(cb.isChecked() for cb in self.enable.values())
        for key in rp.STAGE_KEYS:
            on = self.enable[key].isChecked()
            self.order[key].setEnabled(on)
            self.order[key].setMaximum(max(1, n))
            self.order[key].setSpecialValueText("" if on else "–")
            self.forms[key].setEnabled(on)
        keys = self._enabled_keys_in_order()
        text = " → ".join(rp.stage_label(k) for k in keys) or "No stages enabled"
        self.summary_label.setText(f"<b>Runs:</b> {text}")

    # -- collect / save -------------------------------------------------------

    def config(self):
        """Current dialog state as a config dict (raises ValueError)."""
        stages = []
        for key in rp.STAGE_KEYS:
            on = self.enable[key].isChecked()
            stages.append({
                'key': key,
                'enabled': on,
                'order': self.order[key].value() if on else 0,
                'params': self.forms[key].values(),
            })
        config = {
            'version': rp.CONFIG_VERSION,
            'stages': stages,
            'globals': {
                'winsorize_lower_quantile': self.win_lo.value(),
                'winsorize_upper_quantile': self.win_hi.value(),
                'use_float': self.use_float.isChecked(),
                'initial_moving_transform_com': self.init_transform.currentData(),
            },
        }
        errors = rp.validate_config(config)
        if errors:
            raise ValueError("\n".join(errors))
        return config

    def _preview(self):
        try:
            self.preview.setPlainText(rp.preview_command(self.config()))
        except ValueError as e:
            self.preview.setPlainText(f"Can't build the command yet:\n{e}")
        except Exception as e:  # nipype rejected a value
            self.preview.setPlainText(f"antsRegistration would reject these settings:\n{e}")

    def _save(self):
        try:
            config = self.config()
            rp.preview_command(config)      # let nipype vet every value first
        except ValueError as e:
            QMessageBox.warning(self, "Check the parameters", str(e))
            return
        except Exception as e:
            QMessageBox.warning(self, "Check the parameters",
                                f"antsRegistration would reject these settings:\n{e}")
            return
        rp.save_config(config)
        self.saved_config = config
        self.accept()

    def _reset(self):
        answer = QMessageBox.question(
            self, "Reset to defaults?",
            "Discard your custom registration parameters and go back to SAMRI's "
            "defaults (stages chosen by the Elastic and Presurgery checkboxes)?")
        if answer != QMessageBox.Yes:
            return
        rp.reset_config()
        self.was_reset = True
        self.accept()
