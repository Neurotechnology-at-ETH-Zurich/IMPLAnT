"""Packaged-build behaviour that can be checked from source."""
import json
import os
import sys

import paths_config


def test_packaged_build_writes_to_a_user_folder(monkeypatch, tmp_path):
    monkeypatch.delenv('IMPLANT_DATA_DIR', raising=False)
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(paths_config, '_exe_dir', str(tmp_path / 'IMPLAnT.app' / 'Contents' / 'MacOS'))
    monkeypatch.setattr(paths_config, '_user_data_dir', lambda: str(tmp_path / 'user'))
    assert paths_config._pick_data_dir() == str(tmp_path / 'user')
    # an unpacked copy set up the old way keeps its folder
    exe_dir = tmp_path / 'portable'
    exe_dir.mkdir()
    (exe_dir / 'paths_config.json').write_text('{}')
    monkeypatch.setattr(paths_config, '_exe_dir', str(exe_dir))
    assert paths_config._pick_data_dir() == str(exe_dir)
    monkeypatch.setenv('IMPLANT_DATA_DIR', str(tmp_path / 'override'))
    assert paths_config._pick_data_dir() == str(tmp_path / 'override')


def test_source_checkout_keeps_the_repo_folder(monkeypatch):
    monkeypatch.delenv('IMPLANT_DATA_DIR', raising=False)
    monkeypatch.delattr(sys, 'frozen', raising=False)
    assert paths_config._pick_data_dir() == paths_config._base_dir


def test_packaged_claude_bridge_is_its_own_program(monkeypatch, tmp_path):
    from claude_link import home_box
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(tmp_path / 'IMPLAnT'))
    command, args = home_box.bridge_command()
    assert os.path.basename(command) in ('implant-mcp', 'implant-mcp.exe') and args == []
    cfg = json.loads(home_box.desktop_config_snippet())['mcpServers']['implant']
    assert cfg == {'command': command, 'args': []}
    assert home_box.claude_code_command().endswith(f'-- "{command}"')


def test_installer_version_labels():
    sys.path.insert(0, os.path.join(paths_config._base_dir, 'packaging'))
    import build
    assert build.numeric_version('1.2.3-4-gabc123-dirty') == '1.2.3'
    assert build.numeric_version('25c2ffa') == '0.0.0'


def test_windowed_build_gets_std_streams(monkeypatch):
    import worker_dispatch
    monkeypatch.setattr(sys, 'stdout', None)
    monkeypatch.setattr(sys, 'stderr', None)
    worker_dispatch._ensure_std_streams()
    assert sys.stdout is not None and sys.stderr is not None
    sys.stderr.write('ignored')     # writable, goes to the null device
