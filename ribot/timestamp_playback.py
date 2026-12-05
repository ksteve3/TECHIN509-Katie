"""Open an available local catalog video at an indexed subtitle timestamp."""

import os
import subprocess
from pathlib import Path


def installed_player():
    for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        if root := os.environ.get(key):
            candidate = Path(root) / "VideoLAN" / "VLC" / "vlc.exe"
            if candidate.is_file():
                return candidate
    return None


def play_timestamp(catalog, record, begin_ms):
    if type(begin_ms) is not int or not 0 <= begin_ms <= 86_400_000:
        raise ValueError("The subtitle timestamp is invalid.")
    player = installed_player()
    if player is None:
        raise ValueError("VLC is unavailable for timestamp playback.")
    video = catalog.playback_path(record)
    return subprocess.Popen([str(player), "--ignore-config", "--no-one-instance", "--no-plugins-cache",
                             "--no-metadata-network-access", "--no-qt-privacy-ask",
                             f"--start-time={begin_ms / 1000:.3f}", str(video)], shell=False)
