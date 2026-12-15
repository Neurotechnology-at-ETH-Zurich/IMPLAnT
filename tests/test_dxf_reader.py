"""DXF contact reader (electrode2geometry/python/geometry_core.py) and the
Shank Geometry panel's contact picker: layer + drawn region
(trajectory_planning/dxf_contact_picker.py)."""
import numpy as np
import pytest

from electrode2geometry.python import geometry_core as gc


def _dxf(entities, layers=("0",), blocks=""):
    table = "".join(f"0\nLAYER\n2\n{name}\n70\n0\n" for name in layers)
    return ("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1015\n0\nENDSEC\n"
            f"0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n{table}0\nENDTAB\n0\nENDSEC\n"
            f"0\nSECTION\n2\nBLOCKS\n{blocks}0\nENDSEC\n"
            f"0\nSECTION\n2\nENTITIES\n{entities}0\nENDSEC\n0\nEOF\n")


def _lw(layer, pts, extra=""):
    xy = "".join(f"10\n{x}\n20\n{y}\n" for x, y in pts)
    return f"0\nLWPOLYLINE\n8\n{layer}\n90\n{len(pts)}\n70\n1\n{xy}{extra}"


def _poly(layer, pts):
    verts = "".join(f"0\nVERTEX\n8\n{layer}\n10\n{x}\n20\n{y}\n30\n0\n" for x, y in pts)
    return f"0\nPOLYLINE\n8\n{layer}\n66\n1\n70\n1\n{verts}0\nSEQEND\n"


def _circle(layer, cx, cy, r, extra=""):
    return f"0\nCIRCLE\n8\n{layer}\n10\n{cx}\n20\n{cy}\n30\n0\n40\n{r}\n{extra}"


def _square(cx, cy, h=5):
    return [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)]


@pytest.fixture
def mixed(tmp_path):
    """Contacts on 'electrode' (LWPOLYLINE + CIRCLE), a shank outline on
    'outline', an empty 'labels' layer and a pad shape inside a block."""
    ents = (_lw("electrode", _square(0, 0)) + _lw("electrode", _square(20, 100))
            + _circle("electrode", -20, 50, 6)
            + _lw("outline", [(-60, -30), (60, -30), (60, 400), (-60, 400)]))
    block = "0\nBLOCK\n2\nPAD\n" + _lw("0", _square(0, 0)) + "0\nENDBLK\n"
    path = tmp_path / "probe.dxf"
    path.write_text(_dxf(ents, layers=("0", "electrode", "outline", "labels"), blocks=block))
    return str(path)


def test_layers_are_listed_with_shape_counts(mixed):
    assert gc.list_dxf_layers(mixed) == [("0", 0), ("electrode", 3), ("outline", 1), ("labels", 0)]
    assert gc.read_dxf_shapes(mixed)["block_shapes"] == 1


def test_layer_filter_lwpolyline_and_circle(mixed):
    xy = gc.read_electrode_centroids(mixed, layer="electrode")
    # top to bottom; bottom contact at the origin; circle centroid = centre
    np.testing.assert_allclose(xy, [[20, 100], [-20, 50], [0, 0]], atol=1e-9)
    np.testing.assert_allclose(gc.read_electrode_centroids(mixed, um_per_dxf_unit=1000,
                                                           layer="electrode")[0], [20000, 100000])
    # all layers: the outline is (wrongly) a fourth "contact" -- why the picker exists
    assert gc.read_electrode_centroids(mixed).shape == (4, 2)
    with pytest.raises(ValueError, match="layer 'labels'"):
        gc.read_electrode_centroids(mixed, layer="labels")
    result = gc.bend_dxf_probe_geometry(mixed, layer="electrode", bend_radius1=20, bend_radius2=20)
    assert result["Bent_Stop"].shape == (3, 2)


def test_r12_polylines_still_read(tmp_path):
    path = tmp_path / "r12.dxf"
    path.write_text(_dxf(_poly("0", _square(10, 0)) + _poly("0", _square(10, 30))
                         + _poly("0", [(0, 0), (1, 1)])))   # 2 vertices: not a shape
    np.testing.assert_allclose(gc.read_electrode_centroids(str(path)), [[0, 30], [0, 0]])


def test_mirrored_entities_and_block_only_hint(tmp_path):
    flip = "210\n0\n220\n0\n230\n-1\n"
    path = tmp_path / "mirrored.dxf"
    path.write_text(_dxf(_lw("c", _square(10, 0), flip) + _circle("c", 30, 40, 5, flip)))
    np.testing.assert_allclose(gc.read_electrode_centroids(str(path)), [[-20, 40], [0, 0]], atol=1e-9)
    blocks_only = tmp_path / "blocks.dxf"
    blocks_only.write_text(_dxf("", blocks="0\nBLOCK\n2\nP\n" + _lw("0", _square(0, 0)) + "0\nENDBLK\n"))
    with pytest.raises(ValueError, match="explode"):
        gc.read_electrode_centroids(str(blocks_only))


def test_binary_dxf_is_refused(tmp_path):
    path = tmp_path / "bin.dxf"
    path.write_bytes(b"AutoCAD Binary DXF\r\n\x1a\x00rest")
    with pytest.raises(ValueError, match="binary"):
        gc.read_dxf_shapes(str(path))


def test_layer_picker(mw, mixed):
    from trajectory_planning import dxf_contact_picker as picker
    combo = picker.install(mw.ui)
    assert picker.install(mw.ui) is combo                      # once per ui
    assert picker.selected(mw.ui) is None and not combo.isEnabled()
    picker.fill(mw.ui, mixed)
    texts = [combo.itemText(i) for i in range(combo.count())]
    assert texts[0] == "All layers (4 shapes)" and "electrode  (3 shapes)" in texts
    assert picker.selected(mw.ui) == "electrode"                # name-based default
    labels = combo.findData("labels")
    assert not combo.model().item(labels).isEnabled()           # empty layers can't be picked
    combo.setCurrentIndex(0)
    assert picker.selected(mw.ui) is None
    assert picker.default_layer([("A", 3), ("B", 0)]) == "A"
    assert picker.default_layer([("A", 3), ("B", 2)]) is None
    assert picker.default_layer([("Electrode", 64), ("Pads", 64)]) == "Electrode"


def test_region_keeps_contacts_inside(mixed):
    # centroids on 'electrode': (0, 0), (20, 100), (-20, 50)
    xy = gc.read_electrode_centroids(mixed, layer="electrode", region=(-30, 40, 30, 120))
    np.testing.assert_allclose(xy, [[40, 50], [0, 0]], atol=1e-9)   # re-based on the lower one
    # corners in any order
    assert gc.read_electrode_centroids(mixed, layer="electrode", region=(30, 120, -30, 40)).shape == (2, 2)
    with pytest.raises(ValueError, match="inside the selected region"):
        gc.read_electrode_centroids(mixed, layer="electrode", region=(500, 500, 600, 600))
    res = gc.bend_dxf_probe_geometry(mixed, layer="electrode", region=(-30, 40, 30, 120),
                                     bend_radius1=10, bend_radius2=10)
    assert res["Bent_Stop"].shape == (2, 2)


def _lwb(layer, pts_bulges, closed=True):
    """LWPOLYLINE from [(x, y, bulge)]; a vertex's bulge shapes the segment
    from it to the next vertex."""
    body = "".join(f"10\n{x}\n20\n{y}\n" + (f"42\n{b}\n" if b else "") for x, y, b in pts_bulges)
    return f"0\nLWPOLYLINE\n8\n{layer}\n90\n{len(pts_bulges)}\n70\n{1 if closed else 0}\n{body}"


def _line(layer, x0, y0, x1, y1):
    return f"0\nLINE\n8\n{layer}\n10\n{x0}\n20\n{y0}\n11\n{x1}\n21\n{y1}\n"


def _trace(cx, cy, top=4000):
    """A site's trace like the lab's masks: a closed outline whose two
    straight edges (1 either side of the site, each split in two collinear
    pieces) run up to `top`, then arc out into a wide part; rounded end
    around the site."""
    return _lwb("traces", [
        (cx - 1, cy + 10, 0), (cx - 1, 3000, 0), (cx - 1, top, 0.2),
        (cx - 10, top + 100, 0), (cx - 10, top + 2000, 0), (cx + 10, top + 2000, 0),
        (cx + 10, top + 100, -0.2), (cx + 1, top, 0), (cx + 1, 3000, 0),
        (cx + 1, cy + 10, 1)])


@pytest.fixture
def traces(tmp_path):
    """4 circular sites along a V; three fibres drawn as trace outlines, the
    fourth as two separate LINEs."""
    sites = [(0, 0), (-30, 100), (30, 200), (-60, 300)]
    ents = "".join(_circle("sites", x, y, 5) for x, y in sites)
    ents += "".join(_trace(x, y) for x, y in sites[:3])
    ents += _line("lines", -61, 310, -61, 4000) + _line("lines", -59, 4000, -59, 310)
    path = tmp_path / "traces.dxf"
    path.write_text(_dxf(ents, layers=("sites", "traces", "lines")))
    return str(path), sites


def test_straight_segments_and_runs(traces):
    info = gc.read_dxf_shapes(traces[0])
    # per trace: 10 edges, 3 of them arcs (skipped) -> 7 straight; + 2 LINEs
    assert len(info["segments"]) == 3 * 7 + 2
    assert info["segment_layers"].count("lines") == 2
    runs = gc.straight_runs(info, "traces")
    # the split edge x = -1 from y 10 to 4000 is one run
    left0 = runs[np.isclose(runs[:, 0], -1) & np.isclose(runs[:, 2], -1)]
    np.testing.assert_allclose(left0, [[-1, 10, -1, 4000]])
    assert not np.isclose(runs[:, 1], runs[:, 3]).any()      # horizontals left out
    assert dict(gc.fiber_layers(info)) == {"sites": 0, "traces": 3 * 4, "lines": 2}


def test_fibre_starts_from_line_pairs(traces):
    path, sites = traces
    info = gc.read_dxf_shapes(path)
    contacts = gc._contact_centroids(info, "sites")
    halves = gc._contact_half_sizes(info, "sites")
    np.testing.assert_allclose(halves, 5, atol=0.01)
    starts, pairs = gc.find_fiber_starts(info, contacts, halves, "traces", 10)
    # the three trace-drawn fibres start where their two lines end (y = 4000);
    # the LINE-drawn one is on another layer
    found = ~np.isnan(starts[:, 0])
    assert found.sum() == 3
    np.testing.assert_allclose(starts[found], np.column_stack([contacts[found, 0], np.full(3, 4000)]),
                               atol=1e-9)
    starts, _ = gc.find_fiber_starts(info, contacts, halves, "lines", 10)
    assert (~np.isnan(starts[:, 0])).sum() == 1
    # lines starting further away than the search distance don't count
    # (the traces start 5 above the 5-radius sites: 0 left over)
    starts, _ = gc.find_fiber_starts(info, contacts, halves, "traces", 4)
    assert np.isnan(starts[:, 0]).all()

    res = gc.bend_dxf_probe_geometry(path, layer="sites", region=(-40, -10, 40, 210),
                                     fiber_layer="traces", fiber_reach_um=10,
                                     bend_radius1=20, bend_radius2=20)
    assert res["fiberStartsFromDrawing"]
    np.testing.assert_allclose(res["Electrode_Start"][:, 1], 4000)   # bottom site is at y = 0
    np.testing.assert_allclose(res["Electrode_Start"][:, 0], res["Electrode_Stop"][:, 0])
    with pytest.raises(ValueError, match="Only 1 of 4 contacts have a fibre on layer 'lines'"):
        gc.bend_dxf_probe_geometry(path, layer="sites", fiber_layer="lines")
    with pytest.raises(ValueError, match="No of 4 contacts"):
        gc.bend_dxf_probe_geometry(path, layer="sites", fiber_layer="traces", fiber_reach_um=4)


def test_picker_set_and_clear(mw, mixed):
    from trajectory_planning import dxf_contact_picker as picker
    ui = mw.ui
    picker.fill(ui, mixed)
    assert ui.label_dxf_region.text() == "All 3 contacts on the layer are used."
    assert not ui.pushButton_dxf_region_set.isEnabled()
    fired = []
    ui.dxf_selection.changed.connect(lambda: fired.append(1))
    # a drawn rectangle is pending: shown, but not used until Set
    t = ui.dxf_selection.targets[picker.CONTACTS]
    t.pending = (-30, 40, 30, 120)
    picker._refresh(ui)
    assert picker.region(ui) is None and not fired
    assert ui.label_dxf_region.text().startswith("Rectangle: 2 of 3 contacts")
    picker.set_selection(ui, picker.CONTACTS)
    assert picker.region(ui) == (-30.0, 40.0, 30.0, 120.0) and fired
    assert ui.label_dxf_region.text() == "2 of 3 contacts set as channels."
    picker.clear_selection(ui, picker.CONTACTS)
    assert picker.region(ui) is None
    picker.set_selection(ui, picker.CONTACTS, (0, 0, 1, 1))
    picker.fill(ui, mixed)                            # a new file forgets selections
    assert picker.region(ui) is None


def test_picker_fibres(mw, traces):
    from trajectory_planning import dxf_contact_picker as picker
    ui = mw.ui
    picker.fill(ui, traces[0])
    assert ui.comboBox_dxf_layer.currentData() == "sites"
    assert ui.label_dxf_fibers.text().startswith("None")
    assert picker.fiber_layer(ui) is None and ui.spinBox_artificial_extension.isEnabled()
    fc = ui.comboBox_dxf_fiber_layer
    assert [fc.itemData(i) for i in range(fc.count())] == [None, "sites", "traces", "lines"]
    ui.doubleSpinBox_dxf_fiber_reach.setValue(10)
    fc.setCurrentIndex(fc.findData("traces"))
    assert picker.fiber_layer(ui) == "traces" and picker.fiber_reach_um(ui) == 10
    assert not ui.spinBox_artificial_extension.isEnabled()
    assert ui.label_dxf_fibers.text().startswith("Fibres found for 3 of 4 channels")
    assert len(ui.dxf_selection.missing_dots.data) == 1
    picker.set_selection(ui, picker.CONTACTS, (-40, -10, 40, 210))
    assert ui.label_dxf_fibers.text() == "Fibres found for all 3 channels."
    xd, _ = ui.dxf_selection.fibers.getData()
    assert len(xd) == 6                                # 3 start -> contact lines
    xr, _ = ui.dxf_selection.runs.getData()
    assert len(xr) == 12                               # their 6 lines
    fc.setCurrentIndex(0)
    assert picker.fiber_layer(ui) is None and ui.spinBox_artificial_extension.isEnabled()


def test_etch_layer_is_the_default_fibre_layer(mw, traces, tmp_path):
    from trajectory_planning import dxf_contact_picker as picker
    path = tmp_path / "etch.dxf"
    path.write_text(open(traces[0]).read().replace("traces", "Etch_lines"))
    picker.fill(mw.ui, str(path))
    assert picker.fiber_layer(mw.ui) == "Etch_lines"
    assert mw.ui.label_dxf_fibers.text().startswith("Fibres found for 3 of 4")
    picker.fill(mw.ui, traces[0])                     # no etch-named layer
    assert picker.fiber_layer(mw.ui) is None
