# This Python file uses the following encoding: utf-8
"""Download-with-progress + checksum check shared by the archive-based
atlas fetchers (atlas_fetch_nmt.py, atlas_fetch_mbm.py)."""
import hashlib
import os
import tempfile

import requests
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox, QProgressDialog

_CHUNK_BYTES = 1024 * 1024  # 1MB


def _download(url, sha256, what, dlg, label):
    """One archive to a temp file; returns its path. Raises on cancel
    (KeyboardInterrupt) or checksum mismatch (ValueError)."""
    response = requests.get(url, stream=True, timeout=30)
    response.raise_for_status()
    total_bytes = int(response.headers.get('Content-Length', 0))
    dlg.setLabelText(label)
    dlg.setValue(0)
    fd, tmp_path = tempfile.mkstemp(suffix='.tgz')
    received = 0
    sha = hashlib.sha256()
    try:
        with os.fdopen(fd, 'wb') as f:
            for chunk in response.iter_content(chunk_size=_CHUNK_BYTES):
                if not chunk:
                    continue
                f.write(chunk)
                sha.update(chunk)
                received += len(chunk)
                if total_bytes:
                    dlg.setValue(int(received / total_bytes * 100))
                QApplication.processEvents()
                if dlg.wasCanceled():
                    raise KeyboardInterrupt("Atlas download cancelled")
        dlg.setValue(100)
        if sha.hexdigest() != sha256:
            raise ValueError(
                f"The downloaded {what} archive {os.path.basename(url)} doesn't "
                f"match the expected checksum (got {sha.hexdigest()}). The "
                "provider may have published a new version.")
    except BaseException:
        os.remove(tmp_path)
        raise
    return tmp_path


def fetch_and_convert(parent_widget, *, url=None, sha256=None, downloads=None,
                      what, size_text, convert, files_present, target_dir):
    """Download one archive (url, sha256) or several (downloads: a list of
    (url, sha256)) to temp files with a cancellable progress dialog, check
    each SHA-256, then convert(path, dialog) -- or convert(paths, dialog)
    when downloads is given. True once files_present(); False on cancel or
    failure (after a message box)."""
    if files_present():
        return True
    several = downloads is not None
    downloads = downloads if several else [(url, sha256)]
    paths = []
    dlg = None
    try:
        dlg = QProgressDialog(f"Downloading {what} (~{size_text})…",
                              "Cancel", 0, 100, parent_widget)
        dlg.setWindowTitle("Downloading Atlas Files")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        for i, (u, sha) in enumerate(downloads):
            part = f" ({i + 1}/{len(downloads)})" if len(downloads) > 1 else ""
            paths.append(_download(u, sha, what, dlg,
                                   f"Downloading {what}{part} (~{size_text} in all)…"))
        convert(paths if several else paths[0], dlg)

    except KeyboardInterrupt:
        return False
    except Exception as exc:
        QMessageBox.critical(parent_widget, "Atlas download failed",
                             f"Could not download/convert the {what}:\n{exc}")
        return False
    finally:
        if dlg is not None:
            dlg.close()
        for p in paths:
            if os.path.exists(p):
                os.remove(p)

    if not files_present():
        QMessageBox.critical(
            parent_widget, "Atlas download failed",
            f"The {what} archive was downloaded and extracted, but the "
            f"expected files still aren't all present under {target_dir}.")
        return False
    return True
