import numpy as np
import pytest

from trajectory_planning import neuropixels as npx


def test_probe_list_has_the_common_probes():
    parts = {pn: n for pn, _desc, n in npx.probes()}
    assert parts["NP1000"] == 1 and parts["NP2013"] == 4 and parts["NP1032"] == 1
    assert not any(d.lower().startswith("duplicate") for _pn, d, _n in npx.probes(False)
                   if _pn in parts)


def test_np1_geometry_matches_probeinterface_layout():
    (shank,) = npx.shank_geometries("NP1000")
    g = shank["geometry"]
    assert g.shape == (384, 2)
    # staggered: row 0 at 27/59 µm from the left edge, row 1 at 11/43; 70 µm shank
    np.testing.assert_allclose(g[:4], [[27 - 35, 209], [59 - 35, 209], [11 - 35, 229], [43 - 35, 229]])
    assert g[:, 1].max() == 209 + 191 * 20
    np.testing.assert_allclose(shank["outline"][2], [0, 0])          # the tip
    assert shank["outline"][0, 1] == 10000


def test_np2_four_shank_default_and_limits():
    shanks = npx.shank_geometries("NP2013")
    assert len(shanks) == 4 and all(len(s["geometry"]) == 96 for s in shanks)
    np.testing.assert_allclose([s["geometry"][0, 0] for s in shanks],
                               np.array([0, 250, 500, 750]) + 27 - 35)
    g = npx.shank_geometries("NP2013", 10, 100)[0]["geometry"]
    np.testing.assert_allclose(g[0], [27 - 35, 206 + 50 * 15])        # site 100 = row 50
    with pytest.raises(ValueError, match="more than the 384 channels"):
        npx.shank_geometries("NP2013", 200)
    with pytest.raises(ValueError, match="don't fit"):
        npx.shank_geometries("NP1000", 10, 955)
    assert npx.default_sites_per_shank("NP2020") == 384             # quad base: 1536


def test_shank_setup_dialog_neuropixels(qapp):
    from trajectory_planning.shank_setup_dialog import ShankSetupDialog
    dlg = ShankSetupDialog()
    assert dlg.neuropixels_settings() is None
    dlg.radio_neuropixels.setChecked(True)
    dlg.comboBox_neuropixels.setCurrentIndex(dlg.comboBox_neuropixels.findData("NP2013"))
    assert dlg.spinBox_n_shanks.value() == 4 and not dlg.spinBox_n_shanks.isEnabled()
    assert dlg.spinBox_np_sites.value() == 96 and dlg.spinBox_np_sites.maximum() == 96
    n, mode, *_ = dlg.get_values()
    assert (n, mode) == (4, "neuropixels")
    assert dlg.neuropixels_settings() == ("NP2013", 96, 0)


def test_planner_commits_every_shank():
    from types import SimpleNamespace
    from trajectory_planning.dfx_geometry import DfxGeometry
    drawn = []
    tp = SimpleNamespace(dfx_shank_data={}, dfx_result=object(),
                         draw_dfx_probe_overview=lambda: drawn.append(1))
    DfxGeometry.set_neuropixels_geometry(tp, "NP2013")
    assert sorted(tp.dfx_shank_data) == [0, 1, 2, 3] and drawn and tp.dfx_result is None
    d = tp.dfx_shank_data[3]
    assert d["channels"][0] == 288 and d["neuropixels"] == "NP2013"
    assert d["result"]["Bent_Stop"].shape == (96, 2)
