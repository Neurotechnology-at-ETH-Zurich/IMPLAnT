# This Python file uses the following encoding: utf-8
"""Download the external programs a packaged IMPLAnT bundles, for the
platform this runs on (used by the CI workflow before packaging/build.py):

- ANTs (registration): the six tools samri's pipelines call, from the
  official ANTsX/ANTs GitHub release, into ants/bin/
- ffprobe (video frame rates in Electrophysiology), an LGPL static build from
  BtbN/FFmpeg-Builds, into ffmpeg/bin/ -- Windows and Linux only; on macOS
  IMPLAnT uses an ffprobe on PATH (e.g. Homebrew's) when there is one.

Existing files are left alone, so a local ants/bin is never overwritten.
    python packaging/fetch_tools.py [--ants-version 2.6.5]
"""
import argparse
import io
import os
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ANTS_TOOLS = ['antsRegistration', 'antsApplyTransforms', 'N4BiasFieldCorrection',
              'antsAffineInitializer', 'MeasureImageSimilarity', 'WarpTimeSeriesImageMultiTransform']
EXE = '.exe' if os.name == 'nt' else ''


def ants_asset(version):
    machine = platform.machine().lower()
    if sys.platform == 'darwin':
        return (f'ants-{version}-macos-14-ARM64-clang.zip' if machine in ('arm64', 'aarch64')
                else f'ants-{version}-macos-15-intel-X64-clang.zip')
    if os.name == 'nt':
        return f'ants-{version}-windows-2022-X64-VS2019.zip'
    return f'ants-{version}-ubuntu-22.04-X64-gcc.zip'


def ffprobe_asset():
    if os.name == 'nt':
        return 'ffmpeg-master-latest-win64-lgpl.zip'
    if sys.platform.startswith('linux'):
        return 'ffmpeg-master-latest-linux64-lgpl.tar.xz'
    return None


def download(url):
    print(f"downloading {url}", flush=True)
    with urllib.request.urlopen(url, timeout=600) as r:
        return r.read()


def _make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _safe_name(name):
    return not (name.startswith('/') or '..' in name.replace('\\', '/').split('/'))


def fetch_ants(version):
    dest = os.path.join(ROOT, 'ants', 'bin')
    wanted = {t + EXE for t in ANTS_TOOLS}
    if all(os.path.isfile(os.path.join(dest, w)) for w in wanted):
        print("ANTs tools already present in ants/bin")
        return
    os.makedirs(dest, exist_ok=True)
    data = download(f'https://github.com/ANTsX/ANTs/releases/download/v{version}/{ants_asset(version)}')
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in zf.namelist():
            base = os.path.basename(name)
            if base in wanted and '/bin/' in name.replace('\\', '/') and _safe_name(name):
                target = os.path.join(dest, base)
                if not os.path.exists(target):
                    with zf.open(name) as src, open(target, 'wb') as out:
                        shutil.copyfileobj(src, out)
                    _make_executable(target)
                    print(f"  ants/bin/{base}")
    missing = [w for w in wanted if not os.path.isfile(os.path.join(dest, w))]
    if missing:
        sys.exit(f"ANTs release is missing: {missing}")


def fetch_ffprobe():
    asset = ffprobe_asset()
    dest = os.path.join(ROOT, 'ffmpeg', 'bin')
    target = os.path.join(dest, 'ffprobe' + EXE)
    if asset is None:
        print("ffprobe: not bundled on this platform (IMPLAnT uses one on PATH)")
        return
    if os.path.isfile(target):
        print("ffprobe already present in ffmpeg/bin")
        return
    os.makedirs(dest, exist_ok=True)
    data = download(f'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/{asset}')
    member = None
    if asset.endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for name in zf.namelist():
                if name.endswith('/bin/ffprobe.exe') and _safe_name(name):
                    member = name
                    with zf.open(name) as src, open(target, 'wb') as out:
                        shutil.copyfileobj(src, out)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode='r:xz') as tf:
            for info in tf.getmembers():
                if info.isfile() and info.name.endswith('/bin/ffprobe') and _safe_name(info.name):
                    member = info.name
                    with tf.extractfile(info) as src, open(target, 'wb') as out:
                        shutil.copyfileobj(src, out)
    if member is None:
        sys.exit(f"ffprobe not found in {asset}")
    _make_executable(target)
    print(f"  ffmpeg/bin/{os.path.basename(target)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ants-version', default='2.6.5')
    args = ap.parse_args()
    fetch_ants(args.ants_version)
    fetch_ffprobe()


if __name__ == '__main__':
    main()
