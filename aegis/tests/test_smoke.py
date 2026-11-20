from __future__ import annotations

import json
from pathlib import Path
import runpy
import sys

import numpy as np
import pandas as pd
import pytest

import matplotlib.pyplot as plt
from aegisfinance import cashflow_terminal, financial_agent
from aegisfinance.cashflow_terminal import calculate_cashflow
from aegisfinance.financial_agent import (
    DEFAULT_RECOMMENDATIONS,
    _format_cashflow_dates,
    _parse_recommendations,
    generate_pdf,
    get_recommendations,
)
from aegisfinance.io_utils import read_table, to_cents_locale
from aegisfinance.paths import app_data_dir, resource_path
from aegisfinance.aegis_gui import output_directory
from aegisfinance import pipeline
from aegisfinance.pipeline import abrir_documento_automatico, run
from aegisfinance.reconciliation_engine import ReconciliationEngine
from aegisfinance.sample_data import create_sample_files


def test_synthetic_end_to_end_and_integer_cent_reconciliation(tmp_path: Path) -> None:
    ledger_path, bank_path = create_sample_files(tmp_path)
    report = ReconciliationEngine(ledger_path, bank_path).run()
    assert report.summary["conciliado"] == 4
    assert report.summary["discrepancia_fecha"] == 1
    assert report.summary["reconciles"] is True
    assert report.ledger["amount_cents"].dtype == np.dtype("int64")
    assert report.summary["ledger_total_cents"] == 112_635
    cashflow = calculate_cashflow(report, use_live=False)
    assert isinstance(cashflow.current_cash_cents, int)
    assert cashflow.current_cash_estimated is True
    assert cashflow.average_daily_burn_cents > 0
    assert cashflow.runway_days is not None


def test_input_tolerates_cp1252_semicolon_and_invalid_amount(tmp_path: Path) -> None:
    path = tmp_path / "transactions.csv"
    path.write_bytes(
        "Fecha;Monto;Descripción\n01/10/2026;1.234,56;caf\u00e9\n02/10/2026;;vacío\n"
        .encode("cp1252")
    )
    frame, encoding, delimiter = read_table(path, {"fecha", "monto"})
    assert encoding == "cp1252"
    assert delimiter == ";"
    cents = to_cents_locale(frame["Monto"])
    assert int(cents.iloc[0]) == 123_456
    assert pd.isna(cents.iloc[1])


def test_input_tolerates_utf8_bom(tmp_path: Path) -> None:
    path = tmp_path / "bom.csv"
    path.write_text("\ufeffFecha;Monto\n01/10/2026;12,34\n", encoding="utf-8-sig")
    frame, encoding, _ = read_table(path, {"fecha", "monto"})
    assert encoding == "utf-8-sig"
    assert list(frame.columns) == ["Fecha", "Monto"]


def test_input_rejects_malformed_csv_rows_instead_of_skipping_them(
    tmp_path: Path,
) -> None:
    path = tmp_path / "malformed.csv"
    path.write_text(
        "Fecha,Monto,Descripción\n"
        "01/10/2026,12.34,Movimiento válido\n"
        "02/10/2026,56.78,Movimiento con, campo extra\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="filas malformadas"):
        read_table(path, {"fecha", "monto"})


def test_frozen_resource_and_writable_data_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    data = tmp_path / "user-data"
    monkeypatch.setenv("AEGIS_DATA_DIR", str(data))
    local_app_data = tmp_path / "local-app-data"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.chdir(tmp_path)
    assert resource_path("assets", "logo.png") == bundle / "assets" / "logo.png"
    expected_output = local_app_data / "AegisFinance" / "Output"
    assert app_data_dir() == expected_output
    assert output_directory() == expected_output
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert app_data_dir() == data


def test_gui_output_directory_requires_absolute_local_app_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    monkeypatch.setenv("LOCALAPPDATA", "")
    with pytest.raises(RuntimeError, match="LOCALAPPDATA"):
        output_directory()
    monkeypatch.setenv("LOCALAPPDATA", "relative")
    with pytest.raises(RuntimeError, match="absoluta"):
        output_directory()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert output_directory() == tmp_path / "AegisFinance" / "Output"


def test_zero_burn_has_no_infinite_runway(tmp_path: Path) -> None:
    ledger_path, bank_path = create_sample_files(tmp_path)
    report = ReconciliationEngine(ledger_path, bank_path).run()
    report.ledger["amount_cents"] = report.ledger["amount_cents"].abs()
    cashflow = calculate_cashflow(report, use_live=False)
    assert cashflow.average_daily_burn_cents == 0
    assert cashflow.runway_days is None


def test_defensive_ai_parser_uses_executive_fallback() -> None:
    with pytest.raises(ValueError):
        _parse_recommendations({"recommendations": [42]})
    assert DEFAULT_RECOMMENDATIONS


def test_executive_pdf_formatting_uses_clean_dates_and_combined_amounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    figure, axis = plt.subplots()
    try:
        _format_cashflow_dates(axis)
        assert axis.xaxis.get_major_formatter().fmt == "%d/%m"
    finally:
        plt.close(figure)

    ledger_path, bank_path = create_sample_files(tmp_path)
    report = ReconciliationEngine(ledger_path, bank_path).run()
    cashflow = calculate_cashflow(report, use_live=False)
    table_inputs: list[list[list[object]]] = []
    original_table = financial_agent.Table

    def capture_table(data: list[list[object]], *args: object, **kwargs: object) -> object:
        table_inputs.append(data)
        return original_table(data, *args, **kwargs)

    monkeypatch.setattr(financial_agent, "Table", capture_table)
    pdf_path = generate_pdf(
        report, cashflow, tmp_path / "executive.pdf", DEFAULT_RECOMMENDATIONS
    )
    assert pdf_path.is_file()
    exception_table = next(
        table for table in table_inputs
        if table and table[0] == ["Origen", "Fecha", "Monto", "Estado", "Descripción"]
    )
    assert exception_table[1][2] == "PEN 40.00"
    banner = table_inputs[0][0]
    assert "Reporte de Auditoría Financiera B2B - AegisFinance" in banner[0].text
    assert banner[1].text.startswith("Generado: ")


def test_auto_open_document_uses_windows_default_handler(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    document = tmp_path / "report.pdf"
    document.write_bytes(b"%PDF")
    opened: list[str] = []
    monkeypatch.setattr(pipeline.sys, "platform", "win32")
    monkeypatch.setattr(pipeline.os, "startfile", opened.append, raising=False)

    abrir_documento_automatico(document)

    assert opened == [str(document.resolve())]


def test_auto_open_document_skips_missing_or_explicitly_disabled_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(pipeline.sys, "platform", "win32")
    monkeypatch.setattr(pipeline.os, "startfile", opened.append, raising=False)
    abrir_documento_automatico(tmp_path / "missing.pdf")

    document = tmp_path / "report.pdf"
    document.write_bytes(b"%PDF")
    monkeypatch.setenv("AEGIS_DISABLE_AUTO_OPEN", "1")
    abrir_documento_automatico(document)
    assert opened == []


def test_remote_phase_failures_use_deterministic_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ledger_path, bank_path = create_sample_files(tmp_path)
    report = ReconciliationEngine(ledger_path, bank_path).run()
    monkeypatch.setenv("AEGIS_FX_API_URL", "https://unavailable.invalid/fx")
    monkeypatch.setenv("AEGIS_MACRO_API_URL", "https://unavailable.invalid/macro")
    monkeypatch.setattr(
        cashflow_terminal, "http_json",
        lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError("network timeout")),
    )
    cashflow = calculate_cashflow(report)
    assert cashflow.average_daily_burn_cents > 0
    assert "USD/PEN" in cashflow.fx_rates
    assert len(cashflow.warnings) >= 2

    monkeypatch.setenv("AEGIS_CFO_API_URL", "https://unavailable.invalid/cfo")
    monkeypatch.setattr(financial_agent, "http_json", lambda *args, **kwargs: {"recommendations": [42]})
    assert get_recommendations(report, cashflow) == DEFAULT_RECOMMENDATIONS


def test_demo_pipeline_creates_multipage_pdf_and_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "out"
    opened: list[Path] = []

    def open_after_creation(path: Path | str) -> None:
        document = Path(path)
        assert document.is_file()
        opened.append(document)

    monkeypatch.setattr(pipeline, "abrir_documento_automatico", open_after_creation)
    assert run(["--demo", "--output", str(output)]) == 0
    pdf = output / "aegisfinance_report.pdf"
    summary = output / "reconciliation_summary.json"
    assert pdf.is_file() and pdf.stat().st_size > 1000
    assert opened == [pdf]
    assert json.loads(summary.read_text(encoding="utf-8"))["reconciliation"]["reconciles"] is True


def test_pipeline_offline_mode_writes_logs_to_explicit_directory_without_opening_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    output = tmp_path / "artifacts"
    logs = output
    monkeypatch.setenv("AEGIS_CFO_API_URL", "https://must-not-be-called.invalid")
    monkeypatch.setattr(
        pipeline, "abrir_documento_automatico",
        lambda _path: pytest.fail("The --no-open option must suppress PDF opening."),
    )

    assert run([
        "--demo", "--output", str(output), "--log-dir", str(logs),
        "--offline", "--no-open",
    ]) == 0

    assert (output / "aegisfinance_report.pdf").is_file()
    assert (output / "reconciliation_summary.json").is_file()
    assert (logs / "app.log").is_file()


def test_desktop_deploy_copies_application_and_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = tmp_path / "user"
    source = tmp_path / "dist" / "AegisFinance"
    (source / "_internal").mkdir(parents=True)
    (source / "AegisFinance.exe").write_bytes(b"exe")
    (source / "_internal" / "runtime.dll").write_bytes(b"dll")
    monkeypatch.setenv("USERPROFILE", str(profile))
    build_script = Path(__file__).resolve().parents[1] / "build_desktop.py"
    deploy_to_desktop = runpy.run_path(str(build_script))["_deploy_to_desktop"]

    deployed = deploy_to_desktop(source)

    assert deployed == profile / "Desktop" / "AegisFinance"
    assert (deployed / "AegisFinance.exe").read_bytes() == b"exe"
    assert (deployed / "_internal" / "runtime.dll").read_bytes() == b"dll"
    assert (deployed / "Iniciar_AegisFinance.bat").is_file()
