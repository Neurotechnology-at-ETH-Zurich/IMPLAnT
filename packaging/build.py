# This Python file uses the following encoding: utf-8
"""Build IMPLAnT and its installer for the platform this runs on.

    python packaging/build.py [--version 1.2.3] [--skip-pyinstaller] [--skip-self-test]

1. PyInstaller (MRID_GUI.spec) -> dist/IMPLAnT/ (dist/IMPLAnT.app on macOS)
2. `IMPLAnT --self-test` on the result
3. the installer, in dist/:
   - macOS:   IMPLAnT-<version>-macos-<arch>.dmg   (drag to Applications)
   - Windows: IMPLAnT-<version>-windows-x64-setup.exe (Inno Setup; a .zip
              if Inno Setup's iscc is not installed)
   - Linux:   IMPLAnT-<version>-linux-x86_64.tar.gz (unpack, ./install.sh)

PyInstaller cannot cross-compile: each platform's installer is built on
that platform (.github/workflows/build-installers.yml does all three).
ANTs and ffprobe are bundled from ants/bin and ffmpeg/bin when present
(packaging/fetch_tools.py downloads them).
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, 'dist')
HERE = os.path.dirname(os.path.abspath(__file__))
ICON_PNG = os.path.join(ROOT, 'Icons', 'Github', 'IMPLAnT_quad.png')


def git_version():
    try:
        out = subprocess.run(['git', 'describe', '--tags', '--always', '--dirty'], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001
        return '0.0.0'
    return out[1:] if out.startswith('v') else out


def numeric_version(version):
    """'1.2.3-4-gabc' -> '1.2.3'; anything without a leading number -> '0.0.0'
    (installers want a plain dotted version)."""
    head = version.split('-')[0]
    parts = [p for p in head.split('.') if p.isdigit()]
    return '.'.join(parts[:3]) if parts else '0.0.0'


def arch():
    m = platform.machine().lower()
    return {'amd64': 'x86_64', 'x64': 'x86_64', 'aarch64': 'arm64'}.get(m, m)


def run(cmd, **kw):
    print('+', ' '.join(str(c) for c in cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def check_no_secrets():
    """The spec already leaves samri/bruker_info.json out; refuse to build if
    a copy sneaked into a bundled folder under another name/place anyway."""
    for root, _dirs, files in os.walk(DIST):
        if 'bruker_info.json' in files:
            sys.exit(f"Refusing to package: {os.path.join(root, 'bruker_info.json')} is in the build.")


def pyinstaller(version):
    env = dict(os.environ, IMPLANT_VERSION=numeric_version(version))
    run([sys.executable, '-m', 'PyInstaller', 'MRID_GUI.spec', '--noconfirm', '--clean'],
        cwd=ROOT, env=env)


def app_executable():
    if sys.platform == 'darwin':
        return os.path.join(DIST, 'IMPLAnT.app', 'Contents', 'MacOS', 'IMPLAnT')
    return os.path.join(DIST, 'IMPLAnT', 'IMPLAnT.exe' if os.name == 'nt' else 'IMPLAnT')


def self_test():
    report = os.path.join(DIST, 'self-test.txt')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen',
               IMPLANT_DATA_DIR=os.path.join(DIST, 'self-test-data'))
    try:
        code = subprocess.run([app_executable(), '--self-test', report], env=env, timeout=900).returncode
    except subprocess.TimeoutExpired:
        code = 'timeout'
    if os.path.exists(report):
        print(open(report, encoding='utf-8').read())
    if code != 0:
        sys.exit("The packaged app failed its self-test (report above).")
    shutil.rmtree(os.path.join(DIST, 'self-test-data'), ignore_errors=True)


# -------------------------------------------------------------- macOS --
def package_macos(version):
    app = os.path.join(DIST, 'IMPLAnT.app')
    # PyInstaller signs ad hoc; re-sign the whole bundle so the seal covers
    # everything COLLECT/BUNDLE moved in (Apple silicon refuses unsigned code).
    run(['codesign', '--force', '--deep', '--sign', '-', app])
    staging = os.path.join(DIST, 'dmg')
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    run(['ditto', app, os.path.join(staging, 'IMPLAnT.app')])
    os.symlink('/Applications', os.path.join(staging, 'Applications'))
    shutil.copy(os.path.join(HERE, 'README-install.txt'), os.path.join(staging, 'READ ME.txt'))
    out = os.path.join(DIST, f'IMPLAnT-{version}-macos-{arch()}.dmg')
    if os.path.exists(out):
        os.remove(out)
    run(['hdiutil', 'create', '-volname', 'IMPLAnT', '-srcfolder', staging,
         '-fs', 'HFS+', '-format', 'UDZO', '-ov', out])
    shutil.rmtree(staging)
    return out


# ------------------------------------------------------------ Windows --
def find_iscc():
    found = shutil.which('iscc') or os.environ.get('ISCC')
    if found:
        return found
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles')):
        if base:
            path = os.path.join(base, 'Inno Setup 6', 'ISCC.exe')
            if os.path.isfile(path):
                return path
    return None


def windows_icon():
    from PIL import Image
    ico = os.path.join(ROOT, 'build', 'IMPLAnT.ico')
    os.makedirs(os.path.dirname(ico), exist_ok=True)
    Image.open(ICON_PNG).save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico


def package_windows(version):
    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup (iscc) not found: making a .zip instead of a setup program.")
        out = os.path.join(DIST, f'IMPLAnT-{version}-windows-x64.zip')
        shutil.make_archive(out[:-4], 'zip', DIST, 'IMPLAnT')
        return out
    run([iscc, f'/DAppVersion={numeric_version(version)}', f'/DAppVersionLabel={version}',
         f'/DSourceDir={os.path.join(DIST, "IMPLAnT")}', f'/DOutputDir={DIST}',
         f'/DIconFile={windows_icon()}', f'/DLicenseFile={os.path.join(ROOT, "LICENSE")}',
         os.path.join(HERE, 'windows', 'implant.iss')])
    return os.path.join(DIST, f'IMPLAnT-{version}-windows-x64-setup.exe')


# -------------------------------------------------------------- Linux --
def package_linux(version):
    name = f'IMPLAnT-{version}-linux-{arch()}'
    out = os.path.join(DIST, name + '.tar.gz')

    def add(tar, src, arc, mode=None):
        info = tar.gettarinfo(src, arc)
        if mode is not None:
            info.mode = mode
        if info.isfile():
            with open(src, 'rb') as fh:
                tar.addfile(info, fh)
        else:
            tar.addfile(info)

    with tarfile.open(out, 'w:gz') as tar:
        tar.add(os.path.join(DIST, 'IMPLAnT'), arcname=f'{name}/IMPLAnT')
        add(tar, os.path.join(HERE, 'linux', 'install.sh'), f'{name}/install.sh', 0o755)
        add(tar, os.path.join(HERE, 'linux', 'implant.desktop'), f'{name}/implant.desktop', 0o644)
        add(tar, ICON_PNG, f'{name}/implant.png', 0o644)
        add(tar, os.path.join(HERE, 'README-install.txt'), f'{name}/README.txt', 0o644)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--version', default=None, help="version label (default: git describe)")
    ap.add_argument('--skip-pyinstaller', action='store_true', help="package an existing dist/ build")
    ap.add_argument('--skip-self-test', action='store_true')
    args = ap.parse_args()
    version = args.version or git_version()

    if not args.skip_pyinstaller:
        pyinstaller(version)
    check_no_secrets()
    if not args.skip_self_test:
        self_test()
    if sys.platform == 'darwin':
        out = package_macos(version)
    elif os.name == 'nt':
        out = package_windows(version)
    else:
        out = package_linux(version)
    size = os.path.getsize(out) / 1e6
    print(f"\nInstaller: {out} ({size:.0f} MB)")


if __name__ == '__main__':
    main()
