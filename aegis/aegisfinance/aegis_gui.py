"""Windows desktop interface for AegisFinance."""
from __future__ import annotations

from collections.abc import Callable
import ctypes
import logging
import os
import threading
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .pipeline import run
from .paths import resource_path


APP_TITLE = "AegisFinance"
SUPPORTED_INPUTS = {".csv", ".xlsx"}


def output_directory() -> Path:
    """Resolve the required per-user output directory without a CWD fallback."""
    local_app_data = os.environ["LOCALAPPDATA"].strip()
    if not local_app_data:
        raise RuntimeError("Windows no proporcionó una ruta válida para LOCALAPPDATA.")
    root = Path(local_app_data)
    if not root.is_absolute():
        raise RuntimeError("LOCALAPPDATA debe ser una ruta absoluta.")
    return root / "AegisFinance" / "Output"


class AegisFinanceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.iconbitmap(resource_path("icono.ico"))
        self.geometry("850x610")
        self.minsize(760, 560)
        self.configure(fg_color="#0b1220")

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.output_dir = output_directory()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path = ctk.StringVar()
        self.bank_path = ctk.StringVar()
        self.online_enabled = ctk.BooleanVar(value=False)

        self._build_layout()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=36, pady=(30, 18))
        ctk.CTkLabel(
            header,
            text="AegisFinance",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color="#f1f5f9",
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Auditoría y conciliación financiera para tu empresa",
            font=ctk.CTkFont(size=14),
            text_color="#94a3b8",
        ).pack(anchor="w", pady=(5, 0))

        card = ctk.CTkFrame(
            self, corner_radius=18, fg_color="#111c2e", border_width=1,
            border_color="#23334a",
        )
        card.grid(row=1, column=0, sticky="nsew", padx=36, pady=(0, 20))
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(8, weight=1)

        ctk.CTkLabel(
            card,
            text="Archivos de origen",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color="#e2e8f0",
        ).grid(row=0, column=0, sticky="w", padx=24, pady=(23, 15))

        self._file_row(
            card, 1, "Libro Contable (.xlsx/.csv)", self.ledger_path,
            lambda: self._select_file(self.ledger_path),
        )
        self._file_row(
            card, 2, "Extracto Bancario (.xlsx/.csv)", self.bank_path,
            lambda: self._select_file(self.bank_path),
        )

        online_frame = ctk.CTkFrame(card, fg_color="#17243a", corner_radius=12)
        online_frame.grid(row=5, column=0, sticky="ew", padx=24, pady=(20, 0))
        online_frame.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            online_frame,
            text="Fuentes de datos",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color="#e2e8f0",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(13, 3))
        self.mode_label = ctk.CTkLabel(
            online_frame, text="Tasas Offline", text_color="#94a3b8",
        )
        self.mode_label.grid(row=1, column=0, sticky="w", padx=16, pady=(0, 13))
        self.online_switch = ctk.CTkSwitch(
            online_frame,
            text="Consultar API Online",
            variable=self.online_enabled,
            onvalue=True,
            offvalue=False,
            command=self._update_mode_label,
        )
        self.online_switch.grid(row=0, column=1, rowspan=2, sticky="e", padx=16)

        self.run_button = ctk.CTkButton(
            card,
            text="Ejecutar Auditoría Financiera",
            height=48,
            corner_radius=12,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._start_audit,
        )
        self.run_button.grid(row=6, column=0, sticky="ew", padx=24, pady=(22, 12))

        self.progress = ctk.CTkProgressBar(card, mode="indeterminate", height=5)
        self.progress.grid(row=7, column=0, sticky="new", padx=24, pady=(0, 10))
        self.progress.grid_remove()
        self.status = ctk.CTkLabel(
            card,
            text="Los reportes y registros se guardarán en la carpeta local de AegisFinance.",
            anchor="w",
            justify="left",
            wraplength=700,
            text_color="#94a3b8",
        )
        self.status.grid(row=8, column=0, sticky="ew", padx=24, pady=(0, 22))

        footer = ctk.CTkLabel(
            self,
            text=f"Salida local: {self.output_dir}",
            font=ctk.CTkFont(size=11),
            text_color="#64748b",
            anchor="w",
        )
        footer.grid(row=2, column=0, sticky="ew", padx=38, pady=(0, 20))

    def _file_row(
        self,
        parent: ctk.CTkFrame,
        row: int,
        label: str,
        value: ctk.StringVar,
        command: Callable[[], None],
    ) -> None:
        ctk.CTkLabel(
            parent, text=label, font=ctk.CTkFont(size=13, weight="bold"),
            text_color="#cbd5e1",
        ).grid(row=row * 2 - 1, column=0, sticky="w", padx=24, pady=(8, 6))
        controls = ctk.CTkFrame(parent, fg_color="transparent")
        controls.grid(row=row * 2, column=0, sticky="ew", padx=24)
        controls.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(
            controls, textvariable=value, height=40, state="readonly",
            placeholder_text="Selecciona un archivo...",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 10))
        ctk.CTkButton(
            controls, text="Seleccionar", width=120, height=40,
            fg_color="#263a56", hover_color="#345071", command=command,
        ).grid(row=0, column=1)

    def _select_file(self, variable: ctk.StringVar) -> None:
        selected = filedialog.askopenfilename(
            title="Seleccionar archivo financiero",
            filetypes=[
                ("Libro contable o extracto", "*.xlsx *.csv"),
                ("Excel", "*.xlsx"),
                ("CSV", "*.csv"),
            ],
        )
        if selected:
            variable.set(selected)

    def _update_mode_label(self) -> None:
        self.mode_label.configure(
            text="Consultar API Online" if self.online_enabled.get() else "Tasas Offline"
        )

    def _start_audit(self) -> None:
        ledger = Path(self.ledger_path.get())
        bank = Path(self.bank_path.get())
        for label, path in (("Libro Contable", ledger), ("Extracto Bancario", bank)):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_INPUTS:
                messagebox.showerror(
                    "Archivo requerido",
                    f"Selecciona un archivo .xlsx o .csv válido para {label}.",
                    parent=self,
                )
                return

        use_online = self.online_enabled.get()
        if use_online:
            if not (
                os.environ.get("AEGIS_FX_API_URL", "").strip()
                or os.environ.get("AEGIS_CFO_API_URL", "").strip()
            ):
                messagebox.showerror(
                    "API no configurada",
                    "Para consultar APIs, configura AEGIS_FX_API_URL o "
                    "AEGIS_CFO_API_URL en Windows y vuelve a iniciar AegisFinance.",
                    parent=self,
                )
                return
            consent = messagebox.askyesno(
                "Consulta de servicios externos",
                "La conciliación y algunos datos financieros resumidos pueden "
                "enviarse a los endpoints API configurados. ¿Deseas continuar?",
                parent=self,
            )
            if not consent:
                return

        self.run_button.configure(state="disabled")
        self.online_switch.configure(state="disabled")
        self.progress.grid()
        self.progress.start()
        self.status.configure(text="Procesando archivos y generando el reporte...")
        threading.Thread(
            target=self._run_audit, args=(ledger, bank, use_online), daemon=True,
        ).start()

    def _run_audit(self, ledger: Path, bank: Path, use_online: bool) -> None:
        arguments = [
            "--ledger", str(ledger),
            "--bank", str(bank),
            "--output", str(self.output_dir),
            "--log-dir", str(self.output_dir),
            "--no-open",
        ]
        if not use_online:
            arguments.append("--offline")
        try:
            result = run(arguments)
            if result != 0:
                raise RuntimeError(
                    f"La auditoría terminó con código {result}. "
                    f"Revisa los registros en {self.output_dir}."
                )
            pdf_path = self.output_dir / "aegisfinance_report.pdf"
            if not pdf_path.is_file():
                raise FileNotFoundError(f"No se generó el reporte PDF: {pdf_path}")
        except Exception as exc:
            logging.getLogger("aegisfinance").exception("Falló la auditoría desde la GUI.")
            self.after(0, self._finish_error, str(exc))
            return
        self.after(0, self._finish_success, pdf_path)

    def _finish_error(self, message: str) -> None:
        self._finish()
        self.status.configure(text="La auditoría no pudo completarse.")
        messagebox.showerror("Error de auditoría", message, parent=self)

    def _finish_success(self, pdf_path: Path) -> None:
        self._finish()
        self.status.configure(
            text=(
                "Auditoría completada. PDF y JSON guardados en:\n"
                f"{self.output_dir}"
            ),
            text_color="#86efac",
        )
        try:
            os.startfile(str(pdf_path))
        except (AttributeError, OSError) as exc:
            messagebox.showwarning(
                "Reporte generado",
                f"El reporte se generó, pero Windows no pudo abrirlo automáticamente:\n"
                f"{pdf_path}\n\n{exc}",
                parent=self,
            )
            return
        messagebox.showinfo(
            "Auditoría completada",
            f"El reporte PDF se abrió en el visor predeterminado.\n\n"
            f"Archivos guardados en:\n{self.output_dir}",
            parent=self,
        )

    def _finish(self) -> None:
        self.progress.stop()
        self.progress.grid_remove()
        self.run_button.configure(state="normal")
        self.online_switch.configure(state="normal")


def launch_gui() -> None:
    try:
        if os.name == "nt":
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "mi_empresa.mi_app.1.0"
            )
        app = AegisFinanceApp()
    except (KeyError, OSError, RuntimeError) as exc:
        messagebox.showerror(APP_TITLE, f"No se pudo iniciar AegisFinance:\n{exc}")
        return
    app.mainloop()
