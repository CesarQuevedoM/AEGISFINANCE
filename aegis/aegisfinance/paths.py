"""Resolve bundled read-only resources and persistent writable application data."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Return the source/bundle root; PyInstaller extracts one-file assets to _MEIPASS."""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return Path(bundle_dir).resolve()
    return Path(__file__).resolve().parents[1]


def resource_path(*parts: str) -> Path:
    """Resolve a bundled asset without depending on the process working directory."""
    return resource_root().joinpath(*parts)


def app_data_dir() -> Path:
    """Return a writable data directory without using the working directory."""
    if getattr(sys, "frozen", False):
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if not local_app_data:
            raise RuntimeError("Windows no proporcionó una ruta válida para LOCALAPPDATA.")
        root = Path(local_app_data)
        if not root.is_absolute():
            raise RuntimeError("LOCALAPPDATA debe ser una ruta absoluta.")
        return root / "AegisFinance" / "Output"
    override = os.environ.get("AEGIS_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return resource_root()
