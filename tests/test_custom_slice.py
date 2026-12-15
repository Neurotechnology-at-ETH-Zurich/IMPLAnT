"""Geometry behind the custom (two-line) slice."""
import numpy as np

from trajectory_planning.custom_slice import (line_plane_crossing, plane_frame,
                                              plane_from_inplane_and_normal, sample_plane,
                                              view_to_voxel)

SHAPE = (40, 50, 60)          # z, y, x
SPACING = (0.5, 0.25, 0.1)    # z, y, x (mm)


def _display_xy(view, xyz):
    """rendering.py's _atlas_point_display_xy."""
    x, y, z = xyz
    nz, ny, nx = SHAPE
    sz, sy, sx = SPACING
    if view == 'axial':
        return (nx - 1 - x) * sx, y * sy
    if view == 'coronal':
        return (nx - 1 - x) * sx, z * sz
    return (ny - 1 - y) * sy, z * sz


def test_view_to_voxel_inverts_display():
    p = np.array([12.0, 30.0, 7.0])
    zyx = (int(p[2]), int(p[1]), int(p[0]))
    for view in ('axial', 'coronal', 'sagittal'):
        got = view_to_voxel(view, _display_xy(view, p), zyx, SHAPE, SPACING)
        assert np.allclose(got, p), view


def test_plane_from_inplane_and_normal_lines():
    # in-plane line along x at y=2, z=3; normal line along y -> the plane y=2
    centre, n, off = plane_from_inplane_and_normal([0, 2, 3], [4, 2, 3], [9, 0, 0], [9, 5, 0])
    assert np.allclose(centre, [2, 2, 3]) and np.allclose(abs(n), [0, 1, 0]) and off < 1e-9
    # a normal line drawn 30° off perpendicular: corrected, and reported
    tilted = [0, np.cos(np.radians(30)), 0], [np.sin(np.radians(30)), 0, 0]
    centre, n, off = plane_from_inplane_and_normal([0, 2, 3], [4, 2, 3], [0, 0, 0],
                                                   np.add(*tilted))
    assert np.allclose(abs(n), [0, 1, 0]) and np.isclose(off, 30)
    # the in-plane line lies on the slice
    for p in ([0, 2, 3], [4, 2, 3]):
        assert abs((np.array(p) - centre) @ n) < 1e-9
    # a "normal" along the in-plane line defines nothing
    assert plane_from_inplane_and_normal([0, 0, 0], [1, 0, 0], [2, 0, 0], [5, 0, 0]) is None


def test_normal_line_crossing():
    cross = line_plane_crossing([1, -3, 2], [1, 5, 2], [0, 2, 0], np.array([0, 1.0, 0]))
    assert np.allclose(cross, [1, 2, 2])


def test_plane_frame_matches_views():
    right, up = plane_frame([0, 1, 0])          # coronal-like plane
    assert np.allclose(up, [0, 0, 1]) and np.allclose(right, [-1, 0, 0])
    right, up = plane_frame([1, 0, 0])          # sagittal-like
    assert np.allclose(up, [0, 0, 1]) and np.allclose(right, [0, -1, 0])
    right, up = plane_frame([0, 0, 1])          # axial-like
    assert np.allclose(up, [0, 1, 0]) and np.allclose(right, [-1, 0, 0])


def test_sample_plane_reproduces_a_coronal_slice():
    vol = np.random.default_rng(0).random(SHAPE).astype(np.float32)
    y = 20
    centre = np.array([3.0, y * SPACING[1], 10.0])
    right, up = plane_frame([0, 1, 0])
    (img,), pixel, _ = sample_plane([(vol, 0)], SPACING, centre, right, up)
    assert pixel == min(SPACING)
    # middle row/col of the resampled plane = voxels of slice y
    assert np.isclose(img.mean(), vol[:, y, :].mean(), atol=0.05)
