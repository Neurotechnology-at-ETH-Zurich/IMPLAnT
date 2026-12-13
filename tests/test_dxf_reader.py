"""DXF contact reader (electrode2geometry/python/geometry_core.py) and the
Shank Geometry panel's layer picker (trajectory_planning/dxf_layer_picker.py)."""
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
    from trajectory_planning import dxf_layer_picker as picker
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
