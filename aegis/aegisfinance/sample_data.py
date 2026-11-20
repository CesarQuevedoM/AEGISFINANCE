"""Small synthetic input files for demos and smoke tests."""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def create_sample_files(directory: Path) -> tuple[Path, Path]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    ledger_path = directory / "ledger_sample.xlsx"
    bank_path = directory / "bank_sample.csv"
    ledger = pd.DataFrame({
        "Fecha": ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05"],
        "Monto": ["1250.10", "-220.50", "75.00", "-18.25", "40.00"],
        "Moneda": ["PEN", "PEN", "PEN", "PEN", "PEN"],
        "Descripción": ["Venta cliente Alfa", "Pago proveedor Norte", "Depósito cliente Beta",
                        "Comisión bancaria", "Cobro factura 103"],
        "Referencia": ["FAC-101", "PROV-22", "FAC-102", "COM-01", "FAC-103"],
    })
    ledger.to_excel(ledger_path, index=False)
    bank = pd.DataFrame({
        "Fecha": ["01/10/2026", "03/10/2026", "02/10/2026", "04/10/2026", "08/10/2026"],
        "Monto": ["1.250,10", "75,00", "-220,50", "-18,25", "40,00"],
        "Moneda": ["PEN"] * 5,
        "Descripción": ["VENTA ALFA", "DEPÓSITO BETA", "PAGO PROVEEDOR NORTE", "COMISIÓN", "FACTURA 103"],
        "Referencia": ["FAC-101", "FAC-102", "PROV-22", "COM-01", "FAC-103"],
    })
    bank.to_csv(bank_path, index=False, sep=";", encoding="cp1252")
    return ledger_path, bank_path
