"""Stable PyInstaller entry point with a persistent uncaught-crash report."""
from __future__ import annotations

import sys
import traceback
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def main() -> None:
    try:
        if len(sys.argv) > 1:
            from aegisfinance.pipeline import main

            main()
        else:
            from aegisfinance.aegis_gui import launch_gui

            launch_gui()
    except Exception as exc:
        crash_text = traceback.format_exc()
        crash_path: Path | None = None
        try:
            local_app_data = os.environ["LOCALAPPDATA"].strip()
            if not local_app_data or not Path(local_app_data).is_absolute():
                raise RuntimeError("LOCALAPPDATA no contiene una ruta absoluta.")
            crash_dir = Path(local_app_data) / "AegisFinance" / "Output"
            crash_dir.mkdir(parents=True, exist_ok=True)
            crash_path = crash_dir / "crash_dump.log"
            crash_path.write_text(crash_text, encoding="utf-8")
        except (KeyError, OSError, RuntimeError) as write_error:
            crash_text += f"\nNo se pudo guardar el registro de error: {write_error}"
        if len(sys.argv) > 1 and sys.stderr is not None:
            print(crash_text, file=sys.stderr)
        else:
            from tkinter import messagebox

            suffix = f"\n\nRegistro: {crash_path}" if crash_path else ""
            messagebox.showerror("AegisFinance", f"No se pudo iniciar la aplicación.\n\n{exc}{suffix}")


if __name__ == "__main__":
    main()
