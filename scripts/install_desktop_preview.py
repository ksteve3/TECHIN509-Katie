"""Create the side-by-side Windows preview once, using the current Python environment."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ribot.archive_catalog import Catalog
from ribot.desktop_edition import EDITION, RELEASE_FOLDER
from ribot.local_library import LibraryStore
from ribot.preparedness import APPROVED
from ribot.private_paths import private_path
from ribot.water_supply import SOURCE


def application_files():
    files = [Path("studio.py"), Path(".streamlit/config.toml"), Path("desktop/launcher.pyw"),
             Path("desktop/robot.png"), Path("desktop/RIBOT.ico")]
    files.extend(path.relative_to(ROOT) for path in (ROOT/"ribot").glob("*.py"))
    for filename in APPROVED:
        folder = "assignment5_sources" if filename == SOURCE else "emergency_preparedness"
        files.append(Path("data") / folder / filename)
    return files


def verify(folder):
    for relative in application_files():
        if hashlib.sha256((folder/relative).read_bytes()).digest() != hashlib.sha256((ROOT/relative).read_bytes()).digest():
            raise ValueError(f"Installed file differs: {relative}")


def main(ids):
    if os.name != "nt" or len(ids) > 2 or len(set(ids)) != len(ids):
        raise ValueError("Run on Windows with up to two distinct archive IDs.")
    private = private_path()
    base = private_path(RELEASE_FOLDER)
    target = base/"application"
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    shell = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    desktop = Path(subprocess.check_output([str(shell),"-NoProfile","-Command",
                  "[Environment]::GetFolderPath('DesktopDirectory')"], text=True).strip())
    shortcut = desktop/(EDITION + ".lnk")
    if not desktop.is_dir() or not pythonw.is_file() or shortcut.exists():
        raise ValueError("Edition shortcut already exists or its launch environment is unavailable.")
    catalog = Catalog.read(private)
    previous = private/"desktop-v2"
    if not ids and (previous/"library.sqlite3").is_file():
        ids = [row["uuid"] for row in catalog.enabled(LibraryStore(previous))][:2]
    for uid in ids:
        matches = [r for r in catalog.rows if r.get("uuid")==uid]
        if len(matches)!=1:
            raise ValueError("Archive ID is missing or ambiguous.")
        catalog.archive(matches[0])
    base.mkdir(parents=True,exist_ok=True)
    # Stage on the destination volume so rename publishes a complete verified installation.
    if target.exists():
        verify(target)
    else:
        with tempfile.TemporaryDirectory(dir=base) as staging:
            staged = Path(staging)/"application"
            for relative in application_files():
                destination = staged/relative
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(ROOT/relative,destination)
            verify(staged)
            staged.rename(target)
    db = LibraryStore(base)
    if ids and db.get("approved_archives") is None:
        db.set("approved_archives",ids)
    for name, value in {"performance_profile":"Fast", "evidence_ordering":True,
                        "expanded_keywords":True}.items():
        if db.get(name) is None:
            db.set(name,value)
    (base/"interpreter.txt").write_text(str(pythonw),encoding="utf-8")
    env = dict(os.environ,RIBOT_PREVIEW_SHORTCUT=str(shortcut),RIBOT_PREVIEW_SHELL=str(shell))
    script = """
$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $env:RIBOT_PREVIEW_SHORTCUT) { throw 'Shortcut already exists.' }
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:RIBOT_PREVIEW_SHORTCUT)
$link.TargetPath = $env:RIBOT_PREVIEW_SHELL
$launch = '$base=Join-Path $env:LOCALAPPDATA ''RIBOT\\desktop-2-3''; Set-Location -LiteralPath (Join-Path $base ''application''); $py=Get-Content -LiteralPath (Join-Path $base ''interpreter.txt'') -Encoding UTF8; & $py -B ''.\\desktop\\launcher.pyw'' --edition-2.3'
$link.Arguments = '-NoProfile -NonInteractive -WindowStyle Hidden -Command "' + $launch + '"'
$link.WorkingDirectory = $env:SystemRoot
$link.IconLocation = '%LOCALAPPDATA%\\RIBOT\\desktop-2-3\\application\\desktop\\RIBOT.ico,0'
$link.Description = 'RIBOT 2.3 Intelligence Edition offline desktop preview'
$link.Save()
"""
    subprocess.run([str(shell),"-NoProfile","-NonInteractive","-Command",script],env=env,check=True)
    verify(target)
    print(f"Verified {len(application_files())} runtime files. Preview shortcut: {shortcut}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--approve",action="append",default=[])
    main(parser.parse_args().approve)
