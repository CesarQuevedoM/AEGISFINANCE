"""Shared configuration and report models.

Amounts in the reconciliation core are always signed integer cents. Convert them
to display strings only at the CLI/PDF boundary.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

LOGGER_NAME = "aegisfinance"

CONCILIADO = "CONCILIADO"
DISCREPANCIA_FECHA = "DISCREPANCIA_FECHA"
OMISION_BANCO = "OMISION_BANCO"
OMISION_CONTABILIDAD = "OMISION_CONTABILIDAD"

# Deterministic reference rates (units of local currency per one unit foreign
# currency), kept offline so reports never depend on network availability.
OFFLINE_FX_RATES: dict[str, Decimal] = {
    "USD/PEN": Decimal("3.75"),
    "PEN/USD": Decimal("0.2666666667"),
    "EUR/USD": Decimal("1.08"),
    "USD/EUR": Decimal("0.9259259259"),
    "EUR/PEN": Decimal("4.05"),
    "PEN/EUR": Decimal("0.2469135802"),
}
BASE_CURRENCY = "PEN"


@dataclass(frozen=True)
class ReconConfig:
    max_date_gap_days: int = 10
    date_tolerance_days: int = 2
    min_text_score: float = 0.35
    loose_text_score: float = 0.65
    min_abs_amount_cents: int = 0


@dataclass
class SourceMeta:
    label: str
    path: str
    encoding: str
    delimiter: str
    rows_raw: int
    rows_valid: int
    warnings: list[str] = field(default_factory=list)


@dataclass
class ReconciliationReport:
    config: ReconConfig
    ledger_meta: SourceMeta
    bank_meta: SourceMeta
    ledger: pd.DataFrame
    bank: pd.DataFrame
    matches: pd.DataFrame
    exceptions: pd.DataFrame
    by_currency: pd.DataFrame
    summary: dict[str, Any]


@dataclass
class CashflowReport:
    base_currency: str
    current_cash_cents: int
    average_daily_burn_cents: int
    runway_days: float | None
    daily: pd.DataFrame
    fx_rates: dict[str, str]
    warnings: list[str] = field(default_factory=list)
    current_cash_estimated: bool = False


def to_jsonable(value: Any) -> Any:
    """Convert report values to strict JSON-compatible Python primitives."""
    if is_dataclass(value):
        return to_jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not np.isfinite(value):
        return None
    if value is pd.NA or value is pd.NaT:
        return None
    return value
