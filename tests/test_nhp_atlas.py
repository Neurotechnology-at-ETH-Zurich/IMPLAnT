# This Python file uses the following encoding: utf-8
"""The NMT v2.1 macaque atlas entry (mrid_utils/atlas_registry.py,
mrid_utils/atlas_fetch_nmt.py) and the reference-point renaming it brings
(gui_utils/reference_labels.py)."""
import os

import numpy as np
import pytest

from mrid_utils.atlas_registry import ATLASES, reference_names, is_primate, get_atlas_file_path


def test_macaque_entry_is_complete():
    entry = ATLASES['macaque_nmt']
    for key in ('atlas_volume', 'atlas_labels', 'atlas_template', 'atlas_mask',
                'registration_template', 'registration_mask'):
        assert entry['files'][key]
    assert entry['source'] == 'nmt' and entry['subfolder'] == 'macaque_nmt'
    assert reference_names(entry) == ('EBZ', 'AP ref')
    assert is_primate(entry)
    # the AP reference point is straight posterior of EBZ, same RL/height
    b, l = entry['bregma_coords'], entry['lambda_coords']
    assert b[0] == l[0] and b[2] == l[2] and l[1] < b[1]
    # rodent atlases keep their names
    assert reference_names(ATLASES['whs_sd_rat']) == ('Bregma', 'Lambda')
    assert not is_primate(ATLASES['whs_sd_rat'])


def test_switcher_knows_the_nmt_source():
    from mrid_utils import atlas_switch
    import inspect
    assert "'nmt'" in inspect.getsource(atlas_switch.ensure_atlas_files_available)


def test_arm_key_to_itk_snap_labels(tmp_path):
    from mrid_utils.atlas_fetch_nmt import write_itk_snap_labels_from_arm_key, CA_FIELDS_NAME
    from mrid_utils.handlers import read_itk_snap_labels
    from trajectory_planning.mri_label_overlay import parse_itk_snap_label_file
    key = ("Index\tAbbreviation\tFull_Name\tFirst_Level\tLast_Level\n"
           "4\tCL_area_32\tCL_area_32\t4\t6\n"
           "504\tCR_area_32\tCR_area_32\t4\t6\n"
           "1014\tSL_DGA\tSL_dentate_gyrus_anterior\t6\t6\n"
           "1015\tSL_CAA\tSL_CA1_3_anterior\t6\t6\n"
           "1520\tSR_CAP\tSR_CA1_3_posterior\t6\t6\n")
    path = tmp_path / "arm.label"
    write_itk_snap_labels_from_arm_key(key, str(path))
    labels = parse_itk_snap_label_file(str(path))
    assert labels[4][4] == labels[504][4] == "area 32"        # one name, both sides
    assert labels[4][:3] == labels[504][:3]                    # and one colour
    assert labels[1014][4] == "dentate gyrus anterior"
    assert labels[1015][4] == labels[1520][4] == CA_FIELDS_NAME == ATLASES['macaque_nmt']['ca1_region_name']
    assert labels[0][4] == "Clear Label"
    # the pandas reader used elsewhere keeps names with spaces whole
    df = read_itk_snap_labels(str(path))
    assert "dentate gyrus anterior" in set(df.LABEL)


def test_reference_name_substitution():
    from gui_utils.reference_labels import substitute
    names = ('EBZ', 'AP ref')
    assert substitute("Bregma-Lambda distance", names) == "EBZ-AP ref distance"
    assert substitute("Pick the bregma point", names) == "Pick the EBZ point"
    assert substitute("your picked lambda", names) == "your picked AP ref"
    assert substitute("your picked bregma", ('Interaural', 'Second')) == "your picked interaural"
    assert substitute("Save Cursor Position as Lambda", names) == "Save Cursor Position as AP ref"
    assert substitute("BREGMA", names) == "EBZ"
    assert substitute("no reference here", names) == "no reference here"


def test_relabel_changes_and_restores_widgets(qapp):
    from PySide6 import QtWidgets
    from gui_utils.reference_labels import relabel
    root = QtWidgets.QWidget()
    lay = QtWidgets.QVBoxLayout(root)
    label = QtWidgets.QLabel("Bregma Coordinates xyz")
    button = QtWidgets.QPushButton("Save Cursor Position as Lambda")
    button.setToolTip("Pick the bregma point")
    box = QtWidgets.QGroupBox("Distances between Bregma and Lambda")
    other = QtWidgets.QLabel("Insertion point")
    for w in (label, button, box, other):
        lay.addWidget(w)
    relabel(root, ('EBZ', 'AP ref'))
    relabel(root, ('EBZ', 'AP ref'))          # twice: no compounding
    assert label.text() == "EBZ Coordinates xyz"
    assert button.text() == "Save Cursor Position as AP ref"
    assert button.toolTip() == "Pick the EBZ point"
    assert box.title() == "Distances between EBZ and AP ref"
    assert other.text() == "Insertion point"
    relabel(root, ('Bregma', 'Lambda'))
    assert label.text() == "Bregma Coordinates xyz"
    assert button.toolTip() == "Pick the bregma point"
    assert box.title() == "Distances between Bregma and Lambda"


def test_converted_files_match_ear_bar_zero():
    """Only when the atlas has been fetched into atlas/macaque_nmt/: the
    EBZ voxel sits at physical (0, 0, 0) (to half a voxel), and every label
    in the volume has a name."""
    from paths_config import _paths
    from trajectory_planning.mri_label_overlay import parse_itk_snap_label_file
    entry = ATLASES['macaque_nmt']
    vol_path = get_atlas_file_path(_paths['atlas_folder'], entry, 'atlas_volume')
    if not os.path.exists(vol_path):
        pytest.skip("NMT macaque atlas not fetched")
    import nibabel as nib
    for key in ('atlas_volume', 'atlas_template', 'atlas_mask'):
        img = nib.load(get_atlas_file_path(_paths['atlas_folder'], entry, key))
        ebz_mm = img.affine @ np.array(list(entry['bregma_coords']) + [1])
        assert np.allclose(ebz_mm[:3], 0, atol=0.13), key
    vol = np.asarray(nib.load(vol_path).dataobj)
    labels = parse_itk_snap_label_file(get_atlas_file_path(_paths['atlas_folder'], entry, 'atlas_labels'))
    assert set(np.unique(vol)) <= set(labels)
    ca = [i for i, v in labels.items() if v[4] == entry['ca1_region_name']]
    assert len(ca) == 4 and np.isin(vol, ca).any()
