"""Phase 2: resilient live market data and deterministic cash-flow metrics."""
from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import numpy as np
import pandas as pd

from .models import (
    BASE_CURRENCY, OFFLINE_FX_RATES, CashflowReport, ReconciliationReport,
)
from .runtime import env_endpoint, http_json


def _decimal_rate(value: Any) -> Decimal | None:
    try:
        rate = Decimal(str(value))
    except (ValueError, TypeError, ArithmeticError):
        return None
    return rate if rate.is_finite() and rate > 0 else None


def _extract_rates(payload: Any) -> dict[str, Decimal]:
    if not isinstance(payload, dict):
        raise ValueError("La respuesta FX no es un objeto JSON.")
    candidate = payload.get("rates", payload)
    if not isinstance(candidate, dict):
        raise ValueError("La respuesta FX no contiene un mapa rates.")
    result: dict[str, Decimal] = {}
    for pair, value in candidate.items():
        if "/" not in str(pair):
            continue
        rate = _decimal_rate(value)
        if rate is not None:
            result[str(pair).upper()] = rate
    if not result:
        raise ValueError("La respuesta FX no contiene tasas válidas.")
    return result


def _live_data() -> tuple[dict[str, Decimal], list[str]]:
    logger = logging.getLogger("aegisfinance")
    fx_url = env_endpoint("AEGIS_FX_API_URL")
    macro_url = env_endpoint("AEGIS_MACRO_API_URL")
    tasks: dict[Any, str] = {}
    warnings: list[str] = []
    rates: dict[str, Decimal] = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="aegis-market") as pool:
        if fx_url:
            tasks[pool.submit(http_json, fx_url)] = "FX"
        if macro_url:
            tasks[pool.submit(http_json, macro_url)] = "macro"
        for future in as_completed(tasks):
            kind = tasks[future]
            try:
                payload = future.result()
                if kind == "FX":
                    rates.update(_extract_rates(payload))
                elif not isinstance(payload, (dict, list)):
                    raise ValueError("Respuesta macro con formato inesperado.")
            except Exception as exc:
                message = f"Fase 2 {kind}: fallo remoto; se usa respaldo offline ({exc})."
                logger.warning(message)
                warnings.append(message)
    if not fx_url:
        warnings.append("Sin endpoint FX configurado; se usan tasas históricas offline.")
    return rates, warnings


def _convert_cents(amount_cents: int, currency: str, rates: dict[str, Decimal]) -> int:
    currency = currency.strip().upper() or BASE_CURRENCY
    if currency == BASE_CURRENCY:
        return int(amount_cents)
    key = f"{currency}/{BASE_CURRENCY}"
    rate = rates.get(key, OFFLINE_FX_RATES.get(key))
    if rate is None:
        logging.getLogger("aegisfinance").warning(
            "Sin tipo de cambio para %s; movimiento excluido del agregado base.", key
        )
        return 0
    base_cents = (Decimal(int(amount_cents)) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(base_cents)


def calculate_cashflow(
    report: ReconciliationReport, *, use_live: bool = True
) -> CashflowReport:
    """Build daily base-currency cash movements, burn and safe runway metrics."""
    live_rates, warnings = _live_data() if use_live else ({}, [])
    if not use_live:
        warnings.append("Se aplicó el cálculo determinista con tasas históricas offline.")
    rates = {**{key: Decimal(value) for key, value in OFFLINE_FX_RATES.items()}, **live_rates}
    ledger = report.ledger.copy()
    unsupported = sorted({
        f"{str(currency).strip().upper() or BASE_CURRENCY}/{BASE_CURRENCY}"
        for currency in ledger["currency"].unique()
        if (str(currency).strip().upper() or BASE_CURRENCY) != BASE_CURRENCY
        and f"{str(currency).strip().upper()}/{BASE_CURRENCY}" not in rates
    })
    if unsupported:
        message = (
            "Sin tipo de cambio live u offline para "
            + ", ".join(unsupported)
            + "; esos movimientos no se convierten al total base."
        )
        logging.getLogger("aegisfinance").warning(message)
        warnings.append(message)
    ledger["base_cents"] = [
        _convert_cents(int(amount), str(currency), rates)
        for amount, currency in zip(ledger["amount_cents"], ledger["currency"])
    ]
    ledger["day"] = ledger["date"].dt.normalize()
    daily = ledger.groupby("day").agg(
        net_cents=("base_cents", "sum"),
        outflow_cents=("base_cents", lambda values: -values[values < 0].sum()),
    ).reset_index().sort_values("day").reset_index(drop=True)
    if daily.empty:
        raise ValueError("No hay movimientos válidos para calcular flujo de caja.")

    balances = report.bank.loc[report.bank["balance_cents"].notna()].copy()
    if not balances.empty:
        current_cash_estimated = False
        latest = balances.sort_values("date").iloc[-1]
        current_cash = _convert_cents(
            int(latest["balance_cents"]), str(latest["currency"]), rates
        )
    else:
        current_cash_estimated = True
        current_cash = max(
            0, int(daily["net_cents"].to_numpy(dtype=np.int64).sum(dtype=np.int64))
        )
        warning = "No se encontró saldo bancario; liquidez usa flujo neto del período como estimación."
        logging.getLogger("aegisfinance").warning(warning)
        warnings.append(warning)

    daily["net_cents"] = daily["net_cents"].astype(np.int64)
    daily["outflow_cents"] = daily["outflow_cents"].astype(np.int64)
    observed_days = max((daily["day"].max() - daily["day"].min()).days + 1, 1)
    total_outflow = int(daily["outflow_cents"].to_numpy(dtype=np.int64).sum(dtype=np.int64))
    burn = int((Decimal(total_outflow) / Decimal(observed_days)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    ))
    runway = current_cash / burn if burn > 0 else None
    if runway is not None and not math.isfinite(runway):
        runway = None
    public_rates = {key: str(value) for key, value in rates.items()}
    return CashflowReport(
        BASE_CURRENCY, current_cash, burn, runway, daily,
        public_rates, warnings, current_cash_estimated,
    )


def print_cashflow(report: CashflowReport) -> None:
    """Present money as two-decimal strings; calculations stay in integer cents."""
    print("\nFlujo de caja (estimaciones)")
    print(f"Moneda base: {report.base_currency}")
    label = "Efectivo estimado" if report.current_cash_estimated else "Saldo bancario"
    print(f"{label}: {report.current_cash_cents / 100:.2f}")
    print(f"Quema diaria promedio: {report.average_daily_burn_cents / 100:.2f}")
    runway = f"{report.runway_days:.1f} días" if report.runway_days is not None else "no aplica (sin egresos)"
    print(f"Liquidez restante: {runway}")
