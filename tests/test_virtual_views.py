"""Frame math behind the virtual axial′/coronal′/sagittal′ views."""
import numpy as np

from trajectory_planning.virtual_views import ORIGINAL, VIEWS, axis_rotation, virtual_frames


def test_axis_rotation():
    a, b = np.array([0, 1.0, 0]), np.array([0, 1.0, 1.0]) / np.sqrt(2)
    R = axis_rotation(a, b)
    assert np.allclose(R @ a, b) and np.allclose(R @ R.T, np.eye(3)) and np.isclose(np.linalg.det(R), 1)
    assert np.allclose(axis_rotation(a, -b) @ a, b)          # a normal's sign is ignored
    assert np.allclose(axis_rotation(a, a), np.eye(3))


def test_virtual_frames_orthonormal_and_assigned():
    n = np.array([0.17, -0.72, 0.68]); n /= np.linalg.norm(n)
    frames = virtual_frames('coronal', n)
    assert np.isclose(abs(frames['coronal'][0] @ n), 1)         # coronal′ is the slice
    normals = np.array([frames[v][0] for v in VIEWS])
    assert np.allclose(normals @ normals.T, np.eye(3))          # the three planes are perpendicular
    for v in VIEWS:
        nn, r, u = frames[v]
        # same handedness as the original view (no mirrored virtual view)
        assert np.isclose(np.linalg.det(np.array([nn, r, u])), np.linalg.det(np.array(ORIGINAL[v])))
    # an unrotated slice gives the original views
    same = virtual_frames('axial', [0, 0, 1])
    for v in VIEWS:
        assert all(np.allclose(x, y) for x, y in zip(same[v], ORIGINAL[v]))
