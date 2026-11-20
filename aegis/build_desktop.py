"""Build a Windows onedir distribution with PyInstaller."""
from __future__ import annotations

import os
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ENTRY_POINT = ROOT / "run_app.py"
EXCLUDED_OPTIONAL_PACKAGES = (
    "imageio", "imageio_ffmpeg", "scipy", "sympy", "numba", "llvmlite",
    "pyarrow", "torch", "tensorflow",
    "matplotlib.backends.backend_tkagg",
)


def _clean_build_outputs() -> None:
    for name in ("build", "dist"):
        target = ROOT / name
        if target.is_symlink():
            raise RuntimeError(f"No se limpiará un enlace simbólico de salida: {target}")
        if target.exists():
            if target.resolve().parent != ROOT:
                raise RuntimeError(f"Ruta de limpieza fuera del proyecto: {target}")
            shutil.rmtree(target)


def _deploy_to_desktop(distribution_dir: Path) -> Path:
    user_profile = os.environ.get("USERPROFILE")
    if not user_profile:
        raise RuntimeError("La variable USERPROFILE no está definida.")
    desktop_dir = Path(user_profile) / "Desktop"
    desktop_app_dir = desktop_dir / "AegisFinance"
    desktop_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(distribution_dir, desktop_app_dir, dirs_exist_ok=True)
    launcher = desktop_app_dir / "Iniciar_AegisFinance.bat"
    launcher.write_text(
        '@echo off\r\n'
        'cd /d "%~dp0"\r\n'
        'start "" "%~dp0AegisFinance.exe"\r\n',
        encoding="utf-8",
    )
    executable = desktop_app_dir / "AegisFinance.exe"
    if not executable.is_file() or not (desktop_app_dir / "_internal").is_dir():
        raise RuntimeError(f"La distribución no se copió completamente a {desktop_app_dir}")
    return desktop_app_dir


def main() -> int:
    if sys.platform != "win32":
        print("Este script compila el .exe de Windows y debe ejecutarse en Windows.", file=sys.stderr)
        return 2
    if not ENTRY_POINT.is_file():
        print(f"No se encontró el punto de entrada: {ENTRY_POINT}", file=sys.stderr)
        return 2
    if importlib.util.find_spec("PyInstaller") is None:
        print(
            "PyInstaller no está instalado. Instale requirements-build.txt antes de compilar.",
            file=sys.stderr,
        )
        return 2

    try:
        _clean_build_outputs()
    except OSError as exc:
        print(f"No se pudieron limpiar las carpetas build/dist: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    command = [
        sys.executable, "-m", "PyInstaller",
        "--clean", "--noconfirm", "--onedir",
        "--name", "AegisFinance",
        "--windowed",
        "--icon", str(ROOT / "icono.ico"),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build" / "pyinstaller"),
        "--specpath", str(ROOT / "build" / "pyinstaller"),
        "--hidden-import", "aegisfinance",
        "--hidden-import", "reportlab",
        "--hidden-import", "openpyxl",
        "--hidden-import", "pandas",
        "--hidden-import", "numpy",
        "--hidden-import", "matplotlib",
        "--hidden-import", "matplotlib.backends.backend_agg",
        "--hidden-import", "customtkinter",
        "--collect-all", "aegisfinance",
        "--collect-all", "customtkinter",
        "--collect-data", "matplotlib",
        "--collect-data", "reportlab",
        "--collect-data", "openpyxl",
    ]
    command.extend([
        "--add-data",
        f"{ROOT / 'icono.ico'}{os.pathsep}.",
    ])
    for package in EXCLUDED_OPTIONAL_PACKAGES:
        command.extend(["--exclude-module", package])
    for package in ("numpy.tests", "pandas.tests", "matplotlib.tests", "reportlab.test"):
        command.extend(["--exclude-module", package])

    assets = ROOT / "assets"
    if assets.is_dir():
        command.extend(["--add-data", f"{assets}{os.pathsep}assets"])
    command.append(str(ENTRY_POINT))
    print("Ejecutando:", subprocess.list2cmdline(command))
    result = subprocess.run(command, cwd=ROOT, check=False)
    if result.returncode:
        return result.returncode
    executable = ROOT / "dist" / "AegisFinance" / "AegisFinance.exe"
    if not executable.is_file():
        print("PyInstaller terminó sin producir el ejecutable esperado.", file=sys.stderr)
        return 1
    print(f"Ejecutable creado: {executable}")
    try:
        desktop_app_dir = _deploy_to_desktop(executable.parent)
    except (OSError, RuntimeError) as exc:
        print(f"No se pudo desplegar la aplicación en el Escritorio: {exc}", file=sys.stderr)
        return 2
    print(f"Distribución copiada a: {desktop_app_dir}")
    print("[LISTO] El ejecutable y accesos directos han sido enviados directamente a tu Escritorio.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
