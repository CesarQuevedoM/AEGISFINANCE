"""Phase 3: defensive CFO recommendations and headless PDF reporting."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from .models import CashflowReport, ReconciliationReport
from .runtime import env_endpoint, http_json

DEFAULT_RECOMMENDATIONS = [
    "Revise las partidas no conciliadas y solicite respaldo antes de registrar ajustes.",
    "Mantenga una reserva de liquidez para cubrir compromisos operativos próximos.",
    "Confirme con el banco las diferencias de fecha y los cargos identificados.",
]


def _parse_recommendations(payload: Any) -> list[str]:
    if isinstance(payload, str):
        text = payload.strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
        payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("La respuesta CFO debe ser un objeto JSON.")
    recommendations = payload.get("recommendations", payload.get("recomendaciones"))
    if not isinstance(recommendations, list):
        raise ValueError("La respuesta CFO no contiene una lista de recomendaciones.")
    clean = [item.strip() for item in recommendations if isinstance(item, str) and item.strip()]
    if not clean or len(clean) != len(recommendations):
        raise ValueError("La lista CFO está vacía o contiene elementos no textuales.")
    if len(clean) > 8 or any(len(item) > 600 for item in clean):
        raise ValueError("La respuesta CFO excede los límites de longitud.")
    return clean


def get_recommendations(
    report: ReconciliationReport,
    cashflow: CashflowReport,
    *,
    use_live: bool = True,
) -> list[str]:
    logger = logging.getLogger("aegisfinance")
    if not use_live:
        return DEFAULT_RECOMMENDATIONS.copy()
    endpoint = env_endpoint("AEGIS_CFO_API_URL")
    if not endpoint:
        return DEFAULT_RECOMMENDATIONS.copy()
    payload = {
        "summary": report.summary,
        "cashflow": {
            "base_currency": cashflow.base_currency,
            "current_cash_cents": cashflow.current_cash_cents,
            "average_daily_burn_cents": cashflow.average_daily_burn_cents,
            "runway_days": cashflow.runway_days,
        },
        "instructions": "Devuelve JSON con recommendations: lista de recomendaciones ejecutivas.",
    }
    try:
        return _parse_recommendations(http_json(endpoint, timeout=8.0, payload=payload))
    except Exception as exc:
        logger.warning("Fase 3 CFO: respuesta remota inválida o no disponible; fallback determinista: %s", exc)
        return DEFAULT_RECOMMENDATIONS.copy()


def _money(cents: int, currency: str) -> str:
    return f"{currency} {int(cents) / 100:,.2f}"


def _format_cashflow_dates(axis: Any) -> None:
    axis.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))


def _cashflow_chart(cashflow: CashflowReport) -> BytesIO:
    figure, axis = plt.subplots(figsize=(8.5, 3.2))
    axis.plot(
        cashflow.daily["day"], cashflow.daily["net_cents"] / 100,
        color="#176b87", marker="o", linewidth=1.8,
    )
    axis.axhline(0, color="#555555", linewidth=0.8)
    axis.set_title("Flujo neto diario")
    axis.set_ylabel(cashflow.base_currency)
    axis.grid(axis="y", alpha=0.25)
    _format_cashflow_dates(axis)
    figure.autofmt_xdate(rotation=0, ha="center")
    figure.tight_layout()
    image = BytesIO()
    figure.savefig(image, format="png", dpi=150)
    plt.close(figure)
    image.seek(0)
    return image


def generate_pdf(
    report: ReconciliationReport,
    cashflow: CashflowReport,
    output_path: Path,
    recommendations: list[str] | None = None,
) -> Path:
    """Create a multipage report; content values are validated before formatting."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if recommendations is None:
        recommendations = get_recommendations(report, cashflow)
    else:
        try:
            recommendations = _parse_recommendations({"recommendations": recommendations})
        except (ValueError, TypeError):
            logging.getLogger("aegisfinance").warning(
                "Recomendaciones no válidas para el PDF; se usa el texto ejecutivo predeterminado."
            )
            recommendations = DEFAULT_RECOMMENDATIONS.copy()

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="AegisTitle", parent=styles["Title"], alignment=TA_CENTER,
        textColor=colors.HexColor("#143b55"), spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="AegisSmall", parent=styles["BodyText"], fontSize=8, leading=10,
    ))
    styles.add(ParagraphStyle(
        name="AegisBanner", parent=styles["BodyText"], fontSize=11, leading=14,
        textColor=colors.white, fontName="Helvetica-Bold",
    ))
    styles.add(ParagraphStyle(
        name="AegisBannerDate", parent=styles["BodyText"], fontSize=8, leading=11,
        textColor=colors.white, alignment=2,
    ))
    generated_at = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M %Z")
    banner = Table(
        [[
            Paragraph("Reporte de Auditoría Financiera B2B - AegisFinance", styles["AegisBanner"]),
            Paragraph(f"Generado: {generated_at}", styles["AegisBannerDate"]),
        ]],
        colWidths=[170 * mm, 97 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#143b55")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story: list[Any] = [
        banner,
        Spacer(1, 5 * mm),
        Paragraph("Resumen de caja y conciliación", styles["AegisTitle"]),
        Paragraph("Resumen ejecutivo", styles["Heading2"]),
    ]
    summary = report.summary
    summary_data = [
        ["Indicador", "Resultado"],
        ["Movimientos contables", str(summary["ledger_rows"])],
        ["Movimientos bancarios", str(summary["bank_rows"])],
        ["Conciliados / diferencia de fecha", f'{summary["conciliado"]} / {summary["discrepancia_fecha"]}'],
        ["Descuadre", _money(summary["balance_gap_cents"], cashflow.base_currency)],
        [
            "Efectivo estimado (flujo neto)" if cashflow.current_cash_estimated else "Saldo bancario",
            _money(cashflow.current_cash_cents, cashflow.base_currency),
        ],
        ["Quema diaria promedio", _money(cashflow.average_daily_burn_cents, cashflow.base_currency)],
        ["Días de liquidez", f"{cashflow.runway_days:.1f}" if cashflow.runway_days is not None else "No aplica"],
    ]
    summary_table = Table(summary_data, colWidths=[95 * mm, 70 * mm], repeatRows=1)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#143b55")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#b7c8d1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef4f7")]),
        ("PADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([summary_table, Spacer(1, 6 * mm), Image(_cashflow_chart(cashflow), width=175 * mm, height=66 * mm)])

    story.extend([PageBreak(), Paragraph("Detalle de conciliación", styles["Heading1"])])
    exception_rows = [["Origen", "Fecha", "Monto", "Estado", "Descripción"]]
    for row in report.exceptions.itertuples(index=False):
        description = str(row.description or "").replace("&", "&amp;").replace("<", "&lt;")
        exception_rows.append([
            str(row.source), pd.Timestamp(row.date).strftime("%Y-%m-%d"),
            _money(int(row.amount_cents), str(row.currency or cashflow.base_currency)),
            str(row.status), Paragraph(description[:180], styles["AegisSmall"]),
        ])
    if len(exception_rows) == 1:
        exception_rows.append(["—", "—", "Sin excepciones", "—", ""])
    exception_table = Table(
        exception_rows, colWidths=[30 * mm, 28 * mm, 48 * mm, 48 * mm, 87 * mm], repeatRows=1,
    )
    exception_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#143b55")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#b7c8d1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef4f7")]),
        ("PADDING", (0, 0), (-1, -1), 4),
    ]))
    story.extend([exception_table, Spacer(1, 7 * mm), Paragraph("Recomendaciones ejecutivas", styles["Heading2"])])
    story.extend(Paragraph(f"• {item}", styles["BodyText"]) for item in recommendations)
    if cashflow.warnings:
        story.extend([Spacer(1, 4 * mm), Paragraph("Notas de resiliencia", styles["Heading2"])])
        story.extend(Paragraph(f"• {item}", styles["AegisSmall"]) for item in cashflow.warnings)

    document = SimpleDocTemplate(
        str(output_path), pagesize=landscape(A4), rightMargin=15 * mm, leftMargin=15 * mm,
        topMargin=13 * mm, bottomMargin=13 * mm, title="AegisFinance",
        author="AegisFinance",
    )
    document.build(story)
    return output_path
