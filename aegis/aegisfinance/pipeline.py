"""CLI and resilient orchestration for all three processing phases."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Sequence

from .cashflow_terminal import calculate_cashflow, print_cashflow
from .financial_agent import DEFAULT_RECOMMENDATIONS, generate_pdf, get_recommendations
from .models import CashflowReport, ReconciliationReport, to_jsonable
from .paths import app_data_dir
from .reconciliation_engine import ReconciliationEngine
from .runtime import configure_logging
from .sample_data import create_sample_files


def abrir_documento_automatico(ruta_pdf: Path | str) -> None:
    path = Path(ruta_pdf).resolve()
    if (
        not path.exists()
        or sys.platform != "win32"
        or os.environ.get("AEGIS_DISABLE_AUTO_OPEN") == "1"
    ):
        return
    try:
        os.startfile(str(path))
    except Exception as exc:
        logging.getLogger("aegisfinance").debug(
            "No se pudo abrir automáticamente el documento %s: %s", path, exc
        )


def app_root() -> Path:
    """Resolve writable application data, independently of the working directory."""
    return app_data_dir()


def _arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aegisfinance",
        description="Conciliación bancaria y análisis de flujo de caja para PYMEs.",
    )
    parser.add_argument("--demo", action="store_true", help="crear e ingresar datos sintéticos")
    parser.add_argument("--ledger", type=Path, help="libro contable CSV/Excel")
    parser.add_argument("--bank", type=Path, help="extracto bancario CSV/Excel")
    parser.add_argument("--output", type=Path, help="directorio de artefactos (por defecto carpeta de datos)")
    parser.add_argument("--log-dir", type=Path, help="directorio explícito para app.log")
    parser.add_argument("--offline", action="store_true", help="no consultar servicios de datos externos")
    parser.add_argument("--no-open", action="store_true", help="no abrir automáticamente el reporte PDF")
    return parser.parse_args(argv)


def _offline_cashflow(report: ReconciliationReport, exc: Exception) -> CashflowReport:
    logging.getLogger("aegisfinance").exception(
        "Fase 2 falló; se activa el cálculo determinista offline: %s", exc
    )
    return calculate_cashflow(report, use_live=False)


def run(argv: Sequence[str] | None = None) -> int:
    args = _arguments(argv)
    root = app_root()
    frozen = getattr(sys, "frozen", False)
    output_dir = (args.output or (root if frozen else root / "output")).expanduser().resolve()
    log_dir = args.log_dir.expanduser().resolve() if args.log_dir else (
        root if frozen else root / "logs"
    )
    configure_logging(log_dir)
    logger = logging.getLogger("aegisfinance")
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.demo and (args.ledger is not None or args.bank is not None):
        logger.error("--demo no se puede combinar con --ledger o --bank.")
        return 2
    if (args.ledger is None) != (args.bank is None):
        logger.error("--ledger y --bank deben indicarse juntos.")
        return 2
    if args.demo:
        try:
            ledger_path, bank_path = create_sample_files(output_dir / "demo_inputs")
        except Exception as exc:
            logger.exception("No se pudieron crear los datos sintéticos: %s", exc)
            return 2
    elif args.ledger is not None and args.bank is not None:
        ledger_path, bank_path = args.ledger.expanduser().resolve(), args.bank.expanduser().resolve()
    else:
        logger.error("Debe indicar --demo o ambos --ledger y --bank.")
        return 2

    try:
        engine = ReconciliationEngine(ledger_path, bank_path)
        reconciliation = engine.run()
    except Exception as exc:
        logger.exception("Fase 1 de conciliación falló: %s", exc)
        return 2

    try:
        cashflow = calculate_cashflow(reconciliation, use_live=not args.offline)
    except Exception as exc:
        cashflow = _offline_cashflow(reconciliation, exc)

    try:
        recommendations = get_recommendations(
            reconciliation, cashflow, use_live=not args.offline
        )
    except Exception as exc:
        logger.exception("Fase 3 falló; se usarán recomendaciones predeterminadas: %s", exc)
        recommendations = DEFAULT_RECOMMENDATIONS.copy()

    report_pdf_path = output_dir / "aegisfinance_report.pdf"
    try:
        generate_pdf(reconciliation, cashflow, report_pdf_path, recommendations)
        if not args.no_open:
            abrir_documento_automatico(report_pdf_path)
        json_path = output_dir / "reconciliation_summary.json"
        json_path.write_text(json.dumps(to_jsonable({
            "reconciliation": reconciliation.summary,
            "cashflow": {
                "base_currency": cashflow.base_currency,
                "current_cash_cents": cashflow.current_cash_cents,
                "current_cash_estimated": cashflow.current_cash_estimated,
                "average_daily_burn_cents": cashflow.average_daily_burn_cents,
                "runway_days": cashflow.runway_days,
                "fx_rates": cashflow.fx_rates,
                "warnings": cashflow.warnings,
            },
            "recommendations": recommendations,
        }), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    except Exception as exc:
        logger.exception("No se pudo ensamblar el reporte final: %s", exc)
        return 3

    if sys.stdout is not None:
        print_cashflow(cashflow)
        print(f"\nReporte PDF: {report_pdf_path}")
        print(f"Resumen JSON: {json_path}")
    return 0


def main() -> None:
    sys.exit(run())
