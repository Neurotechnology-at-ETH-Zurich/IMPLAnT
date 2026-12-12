# This Python file uses the following encoding: utf-8
"""Atlas Registration's editable ANTs stages (samri/registration_params.py).

The key guarantee: saving the dialog's defaults unchanged produces exactly
the antsRegistration command SAMRI already builds on its own.
"""
import json
import os

import pytest

from samri import registration_params as rp


def _original_cmd(tmp_path, elastic, presurgery):
    import samri.samri_main  # noqa: F401 -- cmdline patch
    from samri.samri.pipelines.nodes import structural_registration
    fixed = tmp_path / 'atlas_template.nii.gz'
    moving = tmp_path / 'subject_scan.nii.gz'
    fixed.touch()
    moving.touch()
    node, _ = structural_registration(template=str(fixed), name='preview',
                                      reference_template=str(fixed), num_threads=4,
                                      elastic=elastic, presurgery=presurgery)
    node.inputs.moving_image = str(moving)
    return node.interface.cmdline.replace(str(tmp_path) + os.sep, '')


@pytest.mark.parametrize('elastic,presurgery', [(True, False), (False, False), (True, True)])
def test_defaults_reproduce_samri_command(tmp_path, elastic, presurgery):
    config = rp.default_config(elastic, presurgery)
    assert rp.preview_command(config) == _original_cmd(tmp_path, elastic, presurgery)


def test_default_stage_choice_matches_checkboxes():
    assert rp.summary(rp.default_config(elastic=True)) == \
        "Translation → Rigid → Affine → Elastic (SyN)"
    assert rp.summary(rp.default_config(elastic=False)) == "Translation → Rigid → Affine"
    assert rp.summary(rp.default_config(elastic=True, presurgery=True)) == \
        "Translation → Rigid → Affine"


def test_no_saved_config_sends_nothing():
    """Without custom parameters the request is unchanged, so SAMRI keeps
    choosing its stages from the Elastic/Presurgery checkboxes."""
    assert rp.request_fields(None) == {}


def test_custom_order_and_json_round_trip(tmp_path):
    config = rp.default_config()
    order = ['affine', 'rigid', 'bsplinesyn']
    for s in config['stages']:
        s['enabled'] = s['key'] in order
        s['order'] = order.index(s['key']) + 1 if s['enabled'] else 0
    fields = json.loads(json.dumps(rp.request_fields(config)))   # worker payload
    assert [p['transforms'] for p in fields['registration_stages']] == \
        ['Affine', 'Rigid', 'BSplineSyN']
    assert fields['registration_stages'][2]['transform_parameters'] == [0.1, 26, 0, 3]
    cmd = rp.preview_command(config)
    assert cmd.index('Affine[') < cmd.index('Rigid[') < cmd.index('BSplineSyN[ 0.1, 26, 0, 3 ]')
    assert 'Translation[' not in cmd and 'SyN[ 0.1, 3.0' not in cmd


def test_validation_catches_bad_settings():
    config = rp.default_config()
    for s in config['stages']:
        s['enabled'] = False
    assert rp.validate_config(config) == ["Enable at least one registration stage."]

    config = rp.default_config()
    rigid = next(s for s in config['stages'] if s['key'] == 'rigid')
    rigid['params']['shrink_factors'] = [4, 2]
    assert any("same number of levels" in e for e in rp.validate_config(config))

    config = rp.default_config()
    config['stages'][1]['order'] = config['stages'][0]['order']
    assert any("own order number" in e for e in rp.validate_config(config))


def test_save_load_reset(tmp_path):
    path = str(tmp_path / 'registration_params.json')
    assert rp.load_config(path) is None
    config = rp.default_config()
    config['globals']['use_float'] = False
    rp.save_config(config, path)
    assert rp.load_config(path) == config
    rp.reset_config(path)
    assert rp.load_config(path) is None


def test_dialog_keeps_order_unique(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(rp, 'CONFIG_PATH', str(tmp_path / 'registration_params.json'))
    monkeypatch.setattr(rp.load_config, '__defaults__', (rp.CONFIG_PATH,))
    dlg = rp.RegistrationParamsDialog(None, elastic=True)
    assert dlg._enabled_keys_in_order() == ['translation', 'rigid', 'affine', 'syn']

    dlg.order['syn'].setValue(1)              # move SyN to the front: swaps with Translation
    assert dlg._enabled_keys_in_order() == ['syn', 'rigid', 'affine', 'translation']

    dlg.enable['rigid'].setChecked(False)     # remaining stages renumber 1..3
    assert [dlg.order[k].value() for k in dlg._enabled_keys_in_order()] == [1, 2, 3]

    dlg.enable['similarity'].setChecked(True)  # newly enabled stage goes last
    assert dlg._enabled_keys_in_order()[-1] == 'similarity'

    config = dlg.config()
    assert rp.summary(config) == "Elastic (SyN) → Affine → Translation → Similarity"
    dlg.forms['affine'].shrink.setText("8x4")
    with pytest.raises(ValueError, match="same number of levels"):
        dlg.config()


@pytest.mark.parametrize('path', ['samri/_registration_params_dialog.py', 'gui_utils/process_nav.py'])
def test_widget_attributes_do_not_shadow_qt_methods(path):
    """e.g. `self.metric = QComboBox()` replaces QWidget.metric(), which Qt
    calls while painting -- the window then crashes as soon as it's drawn."""
    import re
    from PySide6.QtWidgets import QDialog, QToolBar
    src = open(os.path.join(os.path.dirname(__file__), '..', path)).read()
    attrs = set(re.findall(r"self\.([a-zA-Z_]\w*)\s*=", src))
    assert sorted(a for a in attrs if hasattr(QDialog, a) or hasattr(QToolBar, a)) == []
