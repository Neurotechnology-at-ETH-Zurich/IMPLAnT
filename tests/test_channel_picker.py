"""Channel ID → DXF contact assignment (trajectory_planning/channel_picker.py)."""
import numpy as np

from trajectory_planning import channel_picker as cp


def test_order_is_top_down_then_left_right():
    # two columns at the same depths (y up, tip lowest), plus a lone tip contact
    xy = np.array([[10, 0], [-10, 0], [10, -50], [-10, -50], [0, -120.5]])
    assert cp.contact_order(xy).tolist() == [1, 0, 3, 2, 4]
    assert cp.contact_order(xy, bottom_to_top=True).tolist() == [4, 3, 2, 1, 0]
    # within the same-depth tolerance still counts as side by side
    xy[0, 1] = 1.5
    assert cp.contact_order(xy)[:2].tolist() == [1, 0]


def test_assign_puts_listed_channels_on_rows():
    order = cp.contact_order(np.array([[0, -50], [0, 0], [0, -100]]))
    per_row = cp.assign([7, 8, 9], order)          # 7 on the top contact (row 1)
    assert per_row.tolist() == [8, 7, 9]
    per_row = cp.assign([7, 8, 9], cp.contact_order(np.array([[0, -50], [0, 0], [0, -100]]), True))
    assert per_row.tolist() == [8, 9, 7]           # 7 on the deepest contact (row 2)


def test_xml_window_spans_groups():
    groups = [np.arange(0, 32), np.arange(32, 64), np.arange(64, 128)]
    sources = cp.xml_sources(groups)
    assert len(sources) == 4 and sources[3][0].startswith("All groups in order: 128 ch")
    assert sources[1][0].startswith("Group 2: 32 ch (32 33 34 35 …)")
    # a 48-contact design wired from channel 16 across groups 1 and 2
    assert cp.window(sources[3][1], 16, 48).tolist() == list(range(16, 64))
    assert cp.window(groups[2], 60, 8).size == 4    # runs out: caller warns
