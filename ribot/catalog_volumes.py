"""Read Windows volume identities without traversing their contents."""

import ctypes
import os
import shutil
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Volume:
    id: str
    letter: str
    serial: str
    label: str
    filesystem: str
    size: int
    free: int

    @property
    def root(self):
        return Path(self.letter + ":/")


def discover():
    if os.name != "nt":
        return []
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    mask = api.GetLogicalDrives()
    results = []
    for index in range(26):
        if not mask & (1 << index):
            continue
        letter = chr(65 + index)
        root = letter + ":\\"
        if api.GetDriveTypeW(root) not in (2, 3):
            continue
        guid = ctypes.create_unicode_buffer(80)
        label = ctypes.create_unicode_buffer(261)
        filesystem = ctypes.create_unicode_buffer(64)
        serial = w.DWORD()
        if not api.GetVolumeNameForVolumeMountPointW(root, guid, len(guid)):
            continue
        if not api.GetVolumeInformationW(root, label, len(label), ctypes.byref(serial),
                                         None, None, filesystem, len(filesystem)):
            continue
        try:
            size, _, free = shutil.disk_usage(root)
        except OSError:
            continue
        results.append(Volume(guid.value.casefold(), letter, f"{serial.value:08X}",
                              label.value, filesystem.value, size, free))
    return results



def volume_id(letter):
    if os.name != "nt" or len(letter) != 1 or letter not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        return None
    guid = ctypes.create_unicode_buffer(80)
    if ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(letter + ":\\", guid, len(guid)):
        return guid.value.casefold()
    return None
