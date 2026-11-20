"""Verify and package the onedir release for Windows customers."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist"
APP_DIR = DIST_DIR / "AegisFinance"
EXECUTABLE = APP_DIR / "AegisFinance.exe"
INTERNAL_DIR = APP_DIR / "_internal"
ARCHIVE = DIST_DIR / "AegisFinance_v1.0_Windows.zip"
README_NAME = "LEEME.txt"

README_TEXT = """AEGISFINANCE - WINDOWS
======================

INICIO RAPIDO
1. Extraiga el ZIP completo en una carpeta local.
2. Abra la carpeta AegisFinance.
3. Haga doble clic en Iniciar_AegisFinance.bat para abrir la interfaz de escritorio.
4. Seleccione el libro contable y el extracto bancario, y ejecute la auditoria.

Los reportes PDF, el resumen JSON y app.log se guardan en:
   %LOCALAPPDATA%\\AegisFinance\\Output
El PDF se abre automaticamente en el visor predeterminado. Para usar la CLI:
   AegisFinance.exe --ledger "C:\\ruta\\libro.xlsx" --bank "C:\\ruta\\banco.csv"

MODO API ONLINE
El modo online requiere configurar AEGIS_FX_API_URL o AEGIS_CFO_API_URL en
las variables de entorno de Windows antes de iniciar la aplicacion. El servicio
FX debe devolver JSON con tasas, por ejemplo {"rates":{"USD/PEN":3.75}}.
El servicio CFO recibe un resumen de conciliacion y flujo de caja, y debe
devolver JSON con una lista "recommendations". Use endpoints HTTPS de confianza.
Al activar el modo online, AegisFinance solicita confirmacion porque esos datos
resumidos pueden salir del equipo. En modo offline no se consultan esos servicios.

Conserve juntos AegisFinance.exe y toda la carpeta _internal. No se requiere
instalar Python. Windows puede solicitar confirmacion al abrir un ejecutable
descargado; verifique el origen antes de permitir su ejecucion.

La informacion de salida depende de los archivos de entrada y de los tipos de
cambio de respaldo configurados. Revise las partidas y supuestos antes de tomar
decisiones financieras.
"""
LAUNCHER_NAME = "Iniciar_AegisFinance.bat"
LAUNCHER_TEXT = """@echo off
setlocal
cd /d "%~dp0"
start "" "%~dp0AegisFinance.exe"
"""


def _validate_bundle() -> None:
    if not EXECUTABLE.is_file() or EXECUTABLE.stat().st_size == 0:
        raise FileNotFoundError(f"No se encontró un ejecutable válido: {EXECUTABLE}")
    if not INTERNAL_DIR.is_dir():
        raise FileNotFoundError(f"No se encontró la carpeta de dependencias: {INTERNAL_DIR}")
    required_dirs = (
        "aegisfinance", "customtkinter", "numpy", "pandas", "matplotlib", "reportlab",
    )
    missing_dirs = [name for name in required_dirs if not (INTERNAL_DIR / name).is_dir()]
    if missing_dirs:
        raise FileNotFoundError(
            "Faltan módulos en _internal: " + ", ".join(missing_dirs)
        )
    if not (INTERNAL_DIR / "base_library.zip").is_file():
        raise FileNotFoundError("Falta _internal/base_library.zip.")
    native_files = [
        path for path in INTERNAL_DIR.rglob("*")
        if path.is_file() and path.suffix.lower() in {".dll", ".pyd"}
    ]
    if not native_files:
        raise FileNotFoundError("No se encontraron DLL/PYD requeridos por el runtime.")


def _smoke_test() -> None:
    with tempfile.TemporaryDirectory(prefix="aegisfinance-package-check-") as directory:
        temp_dir = Path(directory)
        output_dir = temp_dir / "output"
        result = subprocess.run(
            [str(EXECUTABLE), "--demo", "--output", str(output_dir)],
            cwd=temp_dir,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
            env={
                **os.environ,
                "LOCALAPPDATA": str(temp_dir / "localappdata"),
                "AEGIS_DISABLE_AUTO_OPEN": "1",
            },
        )
        if result.returncode:
            raise RuntimeError(
                f"El EXE no superó el smoke test (código {result.returncode}).\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        pdf = output_dir / "aegisfinance_report.pdf"
        summary_path = output_dir / "reconciliation_summary.json"
        log_path = temp_dir / "localappdata" / "AegisFinance" / "Output" / "app.log"
        if not pdf.is_file() or pdf.stat().st_size == 0:
            raise RuntimeError("El smoke test no generó un PDF.")
        if not log_path.is_file() or log_path.stat().st_size == 0:
            raise RuntimeError("El smoke test no generó app.log en LOCALAPPDATA.")
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"El smoke test no generó un resumen JSON válido: {exc}") from exc
        if not summary.get("reconciliation", {}).get("reconciles"):
            raise RuntimeError("El smoke test no pasó la invariante de conciliación.")


def create_archive() -> Path:
    _validate_bundle()
    readme = APP_DIR / README_NAME
    readme.write_text(README_TEXT, encoding="utf-8")
    (APP_DIR / LAUNCHER_NAME).write_text(LAUNCHER_TEXT, encoding="utf-8")
    _smoke_test()
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    fd, temporary_name = tempfile.mkstemp(
        prefix="AegisFinance_v1.0_Windows_", suffix=".zip.tmp", dir=DIST_DIR
    )
    os.close(fd)
    temporary_archive = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary_archive, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as archive:
            for path in sorted(APP_DIR.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(DIST_DIR))
        with zipfile.ZipFile(temporary_archive, mode="r") as archive:
            names = set(archive.namelist())
            required = {
                "AegisFinance/AegisFinance.exe",
                "AegisFinance/LEEME.txt",
                f"AegisFinance/{LAUNCHER_NAME}",
                "AegisFinance/_internal/base_library.zip",
            }
            missing = required - names
            if missing:
                raise RuntimeError("El ZIP quedó incompleto: " + ", ".join(sorted(missing)))
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                raise RuntimeError(f"El ZIP contiene un archivo dañado: {corrupt_member}")
        os.replace(temporary_archive, ARCHIVE)
    except Exception:
        temporary_archive.unlink(missing_ok=True)
        raise
    return ARCHIVE


def main() -> int:
    try:
        archive = create_archive()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"No se pudo crear la distribución: {exc}", file=sys.stderr)
        return 1
    print(f"ZIP comercial validado: {archive}")
    print(f"Tamaño: {archive.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
