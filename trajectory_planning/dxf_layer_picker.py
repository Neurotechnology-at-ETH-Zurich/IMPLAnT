# This Python file uses the following encoding: utf-8
""""DXF layer" picker under the Shank Geometry panel's DXF button.

The panel (page_24's groupBox_69) is shared by trajectory planning
(dfx_geometry.DfxGeometry) and 4D electrode localisation
(core/dfx_geometry_4d.Dfx4DGeometry); both call install() and fill(), and
pass selected() on to bend_dxf_probe_geometry(layer=...).

Every layer in the drawing is listed with how many contact-like shapes
(POLYLINE / LWPOLYLINE / CIRCLE) it holds; layers without any are shown but
can't be picked. "All layers" reads every shape, as the reader did before.
"""
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from electrode2geometry.python.geometry_core import list_dxf_layers

ALL_LAYERS = None
# A layer whose name says it holds the recording sites is picked by default.
# ("pad" is left out on purpose: bond pads are usually their own layer.)
_CONTACT_NAME = re.compile(r"electrode|contact|site|recording", re.IGNORECASE)


def install(ui):
    """Put the picker under pushButton_dfx (once per ui build)."""
    if getattr(ui, 'comboBox_dxf_layer', None) is not None:
        return ui.comboBox_dxf_layer
    button = ui.pushButton_dfx
    # The grid that actually holds the button, looked up from the button:
    # at run time ui.gridLayout_208 is not groupBox_69's grid.
    grid = button.parentWidget().layout()
    index = grid.indexOf(button)
    cell = grid.getItemPosition(index) if index >= 0 else (0, 0, 1, 3)
    holder = QWidget(button.parentWidget())
    holder.setObjectName('widget_dxf_file')
    v = QVBoxLayout(holder)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    grid.removeWidget(button)
    button.setParent(holder)
    v.addWidget(button)
    row = QHBoxLayout()
    label = QLabel("DXF layer", holder)
    combo = QComboBox(holder)
    combo.setObjectName('comboBox_dxf_layer')
    combo.setToolTip("Which layer of the DXF holds the electrode contacts. Every layer is "
                     "listed with its number of closed shapes (polylines and circles).")
    combo.addItem("Load a DXF file first", ALL_LAYERS)
    combo.setEnabled(False)
    row.addWidget(label)
    row.addWidget(combo, 1)
    v.addLayout(row)
    grid.addWidget(holder, *cell)
    ui.comboBox_dxf_layer = combo
    return combo


def default_layer(layers):
    """The layer to pre-select from [(name, n_shapes)]."""
    usable = [name for name, n in layers if n > 0]
    named = [name for name in usable if _CONTACT_NAME.search(name)]
    if len(named) == 1:
        return named[0]
    if len(usable) == 1:
        return usable[0]
    return ALL_LAYERS


def fill(ui, path):
    """List `path`'s layers in the picker. Returns [(name, n_shapes)], or
    raises what the DXF reader raised (the picker is then left empty)."""
    combo = install(ui)
    combo.blockSignals(True)
    combo.clear()
    try:
        layers = list_dxf_layers(path)
    except Exception:
        combo.addItem("Couldn't read the DXF", ALL_LAYERS)
        combo.setEnabled(False)
        combo.blockSignals(False)
        raise
    total = sum(n for _, n in layers)
    combo.addItem(f"All layers ({total} shapes)", ALL_LAYERS)
    model = combo.model()
    for name, n in layers:
        combo.addItem(f"{name}  ({n} shape{'s' if n != 1 else ''})" if n
                      else f"{name}  (no closed shapes)", name)
        if not n:
            item = model.item(combo.count() - 1)
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
    default = default_layer(layers)
    combo.setCurrentIndex(0 if default is ALL_LAYERS else max(combo.findData(default), 0))
    combo.setEnabled(True)
    combo.blockSignals(False)
    return layers


def selected(ui):
    """The picked layer name, or None for all layers."""
    combo = getattr(ui, 'comboBox_dxf_layer', None)
    if combo is None or not combo.isEnabled():
        return ALL_LAYERS
    return combo.currentData()
