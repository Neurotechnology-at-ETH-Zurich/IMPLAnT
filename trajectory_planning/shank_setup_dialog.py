# This Python file uses the following encoding: utf-8
import os

from PySide6 import QtCore, QtWidgets

from electrode2geometry.python.geometry_core import parse_neuroscope_xml
from trajectory_planning import neuropixels


class ShankSetupDialog(QtWidgets.QDialog):
    """Asked once, right before insertion-point selection: how many shanks
    the probe has, and whether each shank's contact geometry will be
    user-defined (DXF bending / Shank Geometry panel, non-uniform spacing)
    or pre-defined (equal spacing between electrodes).

    In user-defined mode, a Neuroscope XML (the same format the Shank
    Geometry panel's own "Browse XML" reads via parse_neuroscope_xml) can
    optionally be loaded here up front -- its channel groups both set
    "Number of shanks" directly (one group == one shank) and get carried
    into TrajectoryPlanning's own dfx_xml_groups/dfx_xml_file/
    dfx_xml_nchannels (see registration.py's get_shank_line), so each
    shank's channel numbers are already filled in by the time its DXF
    bending is run (dfx_geometry.py's refresh_dfx_channel_display), instead
    of needing "Browse XML" clicked again once inside that panel.

    The third choice is a Neuropixels probe: its part number sets the
    number of shanks and every shank's contact geometry (from the
    Neuropixels feature table, see trajectory_planning/neuropixels), with
    the recorded sites chosen as a count per shank and a first site."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Shank Setup")
        self.setModal(True)

        self.xml_path = None
        self.xml_groups = []
        self.xml_nchannels = 0

        layout = QtWidgets.QVBoxLayout(self)

        form = QtWidgets.QFormLayout()
        self.spinBox_n_shanks = QtWidgets.QSpinBox()
        self.spinBox_n_shanks.setRange(1, 32)
        self.spinBox_n_shanks.setValue(1)
        form.addRow("Number of shanks", self.spinBox_n_shanks)
        layout.addLayout(form)

        layout.addWidget(QtWidgets.QLabel("Contact geometry:"))
        self.radio_uniform = QtWidgets.QRadioButton(
            "Pre-defined - equal spacing between electrodes")
        self.radio_custom = QtWidgets.QRadioButton(
            "User-defined - import each shank's geometry "
            "(Shank Geometry / DXF bending)")
        self.radio_custom.setChecked(True)
        self.radio_neuropixels = QtWidgets.QRadioButton(
            "Neuropixels probe - geometry from the probe's part number")
        layout.addWidget(self.radio_uniform)
        layout.addWidget(self.radio_custom)
        layout.addWidget(self.radio_neuropixels)

        self.widget_neuropixels = QtWidgets.QWidget()
        npx_form = QtWidgets.QFormLayout(self.widget_neuropixels)
        npx_form.setContentsMargins(24, 0, 0, 0)
        self.comboBox_neuropixels = QtWidgets.QComboBox()
        for pn, description, n_shanks in neuropixels.probes():
            self.comboBox_neuropixels.addItem(f"{pn} - {description.strip()}", pn)
            self.comboBox_neuropixels.setItemData(
                self.comboBox_neuropixels.count() - 1, neuropixels.describe(pn),
                QtCore.Qt.ItemDataRole.ToolTipRole)
        self.spinBox_np_sites = QtWidgets.QSpinBox()
        self.spinBox_np_sites.setToolTip(
            "How many sites are recorded on each shank (the probe records "
            "384 channels at once, split over its shanks)")
        self.spinBox_np_first = QtWidgets.QSpinBox()
        self.spinBox_np_first.setToolTip(
            "The lowest recorded site on each shank, counted from the tip "
            "(0 = the bottom row; 2 sites per row)")
        self.label_np_info = QtWidgets.QLabel()
        self.label_np_info.setWordWrap(True)
        npx_form.addRow("Probe", self.comboBox_neuropixels)
        npx_form.addRow("Sites per shank", self.spinBox_np_sites)
        npx_form.addRow("First site", self.spinBox_np_first)
        npx_form.addRow(self.label_np_info)
        layout.addWidget(self.widget_neuropixels)
        self.comboBox_neuropixels.currentIndexChanged.connect(self._probe_changed)
        self.spinBox_np_sites.valueChanged.connect(self._sites_changed)
        self.spinBox_np_first.valueChanged.connect(self._sites_changed)
        self.radio_neuropixels.toggled.connect(self._mode_changed)
        self._probe_changed()

        xml_layout = QtWidgets.QHBoxLayout()
        self.pushButton_xml = QtWidgets.QPushButton("Load Neuroscope XML…")
        self.pushButton_xml.setToolTip(
            "Optional: sets \"Number of shanks\" from the XML's channel "
            "groups and pre-fills every shank's channel numbers in the "
            "Shank Geometry panel.")
        self.pushButton_xml.clicked.connect(self._browse_xml)
        xml_layout.addWidget(self.pushButton_xml)
        layout.addLayout(xml_layout)
        self.radio_uniform.toggled.connect(self._update_xml_button_visibility)
        self.radio_custom.toggled.connect(self._update_xml_button_visibility)
        self._update_xml_button_visibility()
        self._mode_changed()

        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok |
            QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _probe_changed(self, *_):
        pn = self.comboBox_neuropixels.currentData()
        if pn is None:
            return
        per_shank = neuropixels.max_sites_per_shank(pn)
        n_shanks = len(neuropixels.shank_geometries(pn))
        for spin in (self.spinBox_np_sites, self.spinBox_np_first):
            spin.blockSignals(True)
        self.spinBox_np_sites.setRange(1, min(per_shank,
                                              neuropixels.readout_channels(pn) // n_shanks))
        self.spinBox_np_sites.setValue(neuropixels.default_sites_per_shank(pn))
        self.spinBox_np_first.setValue(0)
        for spin in (self.spinBox_np_sites, self.spinBox_np_first):
            spin.blockSignals(False)
        if self.radio_neuropixels.isChecked():
            self.spinBox_n_shanks.setValue(n_shanks)
        self._sites_changed()

    def _sites_changed(self, *_):
        pn = self.comboBox_neuropixels.currentData()
        if pn is None:
            return
        per_shank = neuropixels.max_sites_per_shank(pn)
        self.spinBox_np_first.setMaximum(per_shank - self.spinBox_np_sites.value())
        g = neuropixels.shank_geometries(pn, self.spinBox_np_sites.value(),
                                         self.spinBox_np_first.value())
        lo, hi = g[0]["geometry"][:, 1].min(), g[0]["geometry"][:, 1].max()
        self.label_np_info.setText(
            f"{neuropixels.describe(pn)}\nRecorded sites span {lo:g}-{hi:g} µm above the "
            f"tip on each of {len(g)} shank{'s' if len(g) > 1 else ''}; the deepest point "
            "you place is the tip.")

    def _mode_changed(self, *_):
        on = self.radio_neuropixels.isChecked()
        self.widget_neuropixels.setVisible(on)
        self.spinBox_n_shanks.setEnabled(not on)
        if on:
            self.spinBox_n_shanks.setValue(
                len(neuropixels.shank_geometries(self.comboBox_neuropixels.currentData())))
        self.adjustSize()

    def neuropixels_settings(self):
        """(part_number, sites_per_shank, first_site) when a Neuropixels
        probe was chosen, else None."""
        if not self.radio_neuropixels.isChecked():
            return None
        return (self.comboBox_neuropixels.currentData(), self.spinBox_np_sites.value(),
                self.spinBox_np_first.value())

    def _update_xml_button_visibility(self):
        # Only "custom" (user-defined) mode has a Shank Geometry panel to
        # feed channel groups into -- "uniform" mode's channels are just a
        # count/separation, set on stackedWidget_geometry's other page.
        self.pushButton_xml.setVisible(self.radio_custom.isChecked())

    def _browse_xml(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Select the Neuroscope XML file", "",
            "Neuroscope XML (*.xml);;All files (*)")
        if not path:
            return
        try:
            groups, n_channels, _skip = parse_neuroscope_xml(path)
        except Exception as exc:  # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "XML parse failed", str(exc))
            return
        if not groups:
            QtWidgets.QMessageBox.warning(
                self, "Empty XML", "No channel groups were found in the XML.")
            return

        self.xml_path = path
        self.xml_groups = groups
        self.xml_nchannels = n_channels
        self.pushButton_xml.setText(os.path.basename(path))
        self.pushButton_xml.setToolTip(path)
        # One channel group per shank -- editable afterward, in case the
        # XML groups don't line up 1:1 with physical shanks for this probe.
        self.spinBox_n_shanks.setValue(len(groups))

    def get_values(self):
        """Return (n_shanks, mode, xml_path, xml_groups, xml_nchannels)
        with mode in {'uniform', 'custom', 'neuropixels'} (the probe: see
        neuropixels_settings). xml_path is None (xml_groups empty,
        xml_nchannels 0) if no XML was loaded here."""
        mode = ("neuropixels" if self.radio_neuropixels.isChecked()
                else "custom" if self.radio_custom.isChecked() else "uniform")
        return (self.spinBox_n_shanks.value(), mode,
                self.xml_path, self.xml_groups, self.xml_nchannels)
