"""Per-channel anatomical regions behind 'Show Anatomical Regions'."""
from types import SimpleNamespace

import numpy as np

from trajectory_planning.channel_regions import channel_regions


class _Img:
    def GetSpacing(self):
        return (0.01, 0.01, 0.01)


def _tp(dfx=None):
    labels = np.zeros((40, 10, 10), dtype=int)    # z, y, x
    labels[:20] = 1                                # deep half
    labels[20:] = 2                                # shallow half
    points = np.array([[5, 5, z] for z in (5, 15, 25, 35)], dtype=float)  # x, y, z
    return SimpleNamespace(
        shank_number=0, channel_points={0: points},
        coords_deepest_point={0: np.array([5.0, 5.0, 5.0])},
        mri_label_vol=labels, movingImg_resampled=_Img(),
        tp_labels={1: (1, 0, 0, 1, "Deep"), 2: (0, 0, 1, 1, "Shallow")},
        dfx_shank_data={} if dfx is None else {0: dfx})


def test_regions_insertion_end_first():
    rows = channel_regions(_tp(), 0)
    assert [r['channel'] for r in rows] == [3, 2, 1, 0]
    assert [r['region'] for r in rows] == ["Shallow", "Shallow", "Deep", "Deep"]
    assert [round(r['height_um']) for r in rows] == [300, 200, 100, 0]
    assert rows[-1]['color'] == (255, 0, 0)


def test_dxf_channel_ids_and_unplaced_shank():
    rows = channel_regions(_tp({"channels": np.array([10, 11, 12, 13])}), 0)
    assert [r['channel'] for r in rows] == [13, 12, 11, 10]
    tp = _tp(); tp.coords_deepest_point = {}
    assert channel_regions(tp, 0) == []


def test_v_lanes():
    from trajectory_planning.channel_regions import v_lanes
    assert v_lanes(4, gap_px=10, dot_px=8, max_lanes=9).tolist() == [0, 0, 0, 0]   # sparse: one column
    lanes = v_lanes(10, gap_px=2, dot_px=8, max_lanes=9)    # needs 4 -> 5 lanes, V per group of 5
    assert lanes.tolist() == [-2, 2, -1, 1, 0] * 2
    assert np.abs(v_lanes(50, gap_px=0.1, dot_px=8, max_lanes=3)).max() == 1   # capped by width
