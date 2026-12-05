"""Shared release identity for the Windows launcher and offline interface."""

import os

EDITION = "RIBOT 2.3 Intelligence Edition"
RELEASE_FOLDER = "desktop-2-3"
DEVELOPMENT_FOLDER = "desktop-intelligence"


def runtime_folder():
    return RELEASE_FOLDER if os.environ.get("RIBOT_DESKTOP_EDITION") == "2.3" else DEVELOPMENT_FOLDER
