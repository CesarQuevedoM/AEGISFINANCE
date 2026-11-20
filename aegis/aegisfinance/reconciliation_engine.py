"""Phase 1: normalize and reconcile accounting and bank transactions."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Final

import numpy as np
import pandas as pd

from .io_utils import norm_text, parse_dates, read_table, to_cents_locale
from .models import (
    CONCILIADO, DISCREPANCIA_FECHA, LOGGER_NAME, OMISION_BANCO,
    OMISION_CONTABILIDAD, ReconConfig, ReconciliationReport, SourceMeta,
)

_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "date": ("fecha", "fecha contable", "fecha valor", "fecha operacion", "fecha de operacion",
             "fecha de movimiento", "date", "transaction date", "posting date", "booking date", "value date"),
    "amount": ("monto", "importe", "amount", "valor", "monto total", "total"),
    "description": ("descripcion", "concepto", "glosa", "detalle", "description", "narrative", "memo", "details",
                    "descripcion del movimiento"),
    "reference": ("referencia", "reference", "nro operacion", "numero de operacion", "n operacion",
                  "nro documento", "documento", "factura", "ref", "id"),
    "balance": ("saldo", "balance", "saldo contable", "running balance"),
    "currency": ("moneda", "currency", "divisa", "ccy"),
}
_IN: Final[dict[str, tuple[str, ...]]] = {
    "bank": ("abono", "abonos", "credito", "creditos", "credit", "deposit", "deposito", "ingreso", "ingresos"),
    "ledger": ("debe", "debito", "debit", "ingreso", "ingresos", "entrada", "cobro", "cobros"),
}
_OUT: Final[dict[str, tuple[str, ...]]] = {
    "bank": ("cargo", "cargos", "debito", "debitos", "debit", "withdrawal", "retiro", "egreso", "egresos"),
    "ledger": ("haber", "credito", "credit", "egreso", "egresos", "salida", "pago", "pagos"),
}
_HINTS: Final[set[str]] = {
    alias for aliases in (*_ALIASES.values(), *_IN.values(), *_OUT.values()) for alias in aliases
}
_STOP: Final[frozenset[str]] = frozenset({
    "de", "la", "el", "los", "las", "del", "por", "para", "con", "sin", "y", "en", "a", "pago",
    "pagos", "transf", "transferencia", "tr", "nro", "num", "numero", "abono", "cargo", "deposito",
    "retiro", "compra", "venta", "sa", "sac", "srl", "eirl", "ltda", "inc", "llc", "the", "of",
    "and", "payment", "transfer", "pos", "ach", "ref",
})


def _resolve(normalized_columns: dict[str, str], aliases: tuple[str, ...]) -> str | None:
    return next((normalized_columns[alias] for alias in aliases if alias in normalized_columns), None)


def _tokens(values: pd.Series) -> pd.Series:
    return values.map(
        lambda text: frozenset(token for token in text.split() if len(token) >= 3 and token not in _STOP)
    )


def normalize_source(path: Path, source: str, config: ReconConfig) -> tuple[pd.DataFrame, SourceMeta]:
    if source not in {"ledger", "bank"}:
        raise ValueError(f"Origen no soportado: {source}")
    raw, encoding, delimiter = read_table(path, _HINTS)
    normalized_columns: dict[str, str] = {}
    for column in raw.columns:
        normalized_columns.setdefault(norm_text(column), column)
    columns = {key: _resolve(normalized_columns, aliases) for key, aliases in _ALIASES.items()}
    credit_column = _resolve(normalized_columns, _IN[source])
    debit_column = _resolve(normalized_columns, _OUT[source])

    date_column = columns["date"]
    if date_column is None:
        raise ValueError(f"[{source}] No se encontró columna de fecha. Columnas: {list(raw.columns)}")

    warnings: list[str] = []
    if columns["amount"] is not None:
        cents = to_cents_locale(raw[columns["amount"]])
    elif credit_column is not None or debit_column is not None:
        inflow = to_cents_locale(raw[credit_column]).abs().fillna(0).astype("Int64") if credit_column else 0
        outflow = to_cents_locale(raw[debit_column]).abs().fillna(0).astype("Int64") if debit_column else 0
        cents = inflow - outflow
        warnings.append("Se normalizaron columnas de crédito/abono y débito/cargo a centavos con signo.")
    else:
        raise ValueError(f"[{source}] No se encontró monto ni columnas débito/crédito. Columnas: {list(raw.columns)}")

    description_column = columns["description"]
    reference_column = columns["reference"]
    description = (
        raw[description_column].fillna("") if description_column else
        raw[reference_column].fillna("") if reference_column else pd.Series("", index=raw.index)
    )
    frame = pd.DataFrame({
        "date": parse_dates(raw[date_column]),
        "amount_cents": cents,
        "currency": (
            raw[columns["currency"]].fillna("").astype(str).str.upper().str.strip()
            if columns["currency"] else ""
        ),
        "description": description.astype(str).str.strip(),
        "reference": (
            raw[reference_column].fillna("").astype(str).str.strip()
            if reference_column else ""
        ),
        "balance_cents": (
            to_cents_locale(raw[columns["balance"]])
            if columns["balance"] else pd.Series(pd.NA, index=raw.index, dtype="Int64")
        ),
    })
    frame["currency"] = frame["currency"].replace({
        "S/": "PEN", "SOLES": "PEN", "US$": "USD", "$": "USD", "DOLARES": "USD",
    })
    rows_raw = len(frame)
    valid = (
        frame["date"].notna()
        & frame["amount_cents"].notna()
        & (frame["amount_cents"].abs() > config.min_abs_amount_cents)
    )
    invalid_count = rows_raw - int(valid.sum())
    if invalid_count:
        warnings.append(f"{invalid_count} filas descartadas (fecha/monto inválido o monto cero).")
    frame = frame.loc[valid].copy()
    if frame.empty:
        raise ValueError(f"[{source}] Sin movimientos válidos tras la sanitización.")
    frame["amount_cents"] = frame["amount_cents"].astype(np.int64)
    frame["desc_norm"] = (frame["description"] + " " + frame["reference"]).map(norm_text)
    frame["tokens"] = _tokens(frame["desc_norm"])
    frame = frame.sort_values("date", kind="stable").reset_index(drop=True)
    frame.insert(0, "id", np.arange(len(frame), dtype=np.int64))
    meta = SourceMeta(source, str(path), encoding, delimiter, rows_raw, len(frame), warnings)
    return frame, meta


def _text_scores(
    ledger_tokens: np.ndarray,
    bank_tokens: np.ndarray,
    ledger_refs: np.ndarray,
    bank_refs: np.ndarray,
) -> np.ndarray:
    scores = np.zeros(len(ledger_tokens), dtype=float)
    for index, (left, right, left_ref, right_ref) in enumerate(
        zip(ledger_tokens, bank_tokens, ledger_refs, bank_refs)
    ):
        if left_ref and left_ref == right_ref:
            scores[index] = 1.0
        elif left and right:
            intersection = len(left & right)
            if intersection:
                scores[index] = 0.5 * intersection / len(left | right) + 0.5 * intersection / min(
                    len(left), len(right)
                )
    return scores


def _candidates(ledger: pd.DataFrame, bank: pd.DataFrame, max_gap_days: int) -> pd.DataFrame:
    left = ledger[["id", "amount_cents", "currency", "date", "tokens", "reference"]].rename(
        columns={"id": "l_id", "date": "l_date", "tokens": "l_tokens", "reference": "l_ref"}
    )
    right = bank[["id", "amount_cents", "currency", "date", "tokens", "reference"]].rename(
        columns={"id": "b_id", "date": "b_date", "tokens": "b_tokens", "reference": "b_ref"}
    )
    pairs = left.merge(right, on=["amount_cents", "currency"], how="inner")
    pairs["date_diff"] = (pairs["b_date"] - pairs["l_date"]).dt.days.astype(np.int64)
    pairs["abs_gap"] = pairs["date_diff"].abs()
    pairs = pairs.loc[pairs["abs_gap"] <= max_gap_days].copy()
    if pairs.empty:
        return pairs.assign(text=pd.Series(dtype=float))
    pairs["text"] = _text_scores(
        pairs["l_tokens"].to_numpy(dtype=object), pairs["b_tokens"].to_numpy(dtype=object),
        pairs["l_ref"].map(norm_text).to_numpy(dtype=object),
        pairs["b_ref"].map(norm_text).to_numpy(dtype=object),
    )
    return pairs.drop(columns=["l_tokens", "b_tokens", "l_ref", "b_ref"]).reset_index(drop=True)


def _assign_one_to_one(pairs: pd.DataFrame, cost: pd.Series) -> pd.DataFrame:
    """Resolve ambiguous candidates through mutually best pairs, then repeat."""
    if pairs.empty:
        return pairs.copy()
    work = pairs.assign(_cost=cost.to_numpy() + np.arange(len(pairs)) * 1e-9)
    selected: list[pd.DataFrame] = []
    while not work.empty:
        best_left = work.loc[work.groupby("l_id")["_cost"].idxmin(), ["l_id", "b_id"]]
        best_right = work.loc[work.groupby("b_id")["_cost"].idxmin(), ["l_id", "b_id"]]
        mutual = best_left.merge(best_right, on=["l_id", "b_id"])
        hits = work.merge(mutual, on=["l_id", "b_id"])
        if hits.empty:
            raise RuntimeError("La asignación uno-a-uno no pudo avanzar.")
        selected.append(hits.drop(columns="_cost"))
        work = work.loc[
            ~work["l_id"].isin(hits["l_id"]) & ~work["b_id"].isin(hits["b_id"])
        ]
    return pd.concat(selected, ignore_index=True)


def reconcile_frames(
    ledger: pd.DataFrame, bank: pd.DataFrame, config: ReconConfig
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    candidates = _candidates(ledger, bank, config.max_date_gap_days)
    tolerance = config.date_tolerance_days
    near = candidates.loc[candidates["abs_gap"] <= tolerance].copy()
    if not near.empty:
        left_degree = near.groupby("l_id")["b_id"].transform("size")
        right_degree = near.groupby("b_id")["l_id"].transform("size")
        near = near.loc[
            (near["text"] >= config.min_text_score)
            | ((left_degree == 1) & (right_degree == 1))
        ]
    matched_near = _assign_one_to_one(
        near, near["abs_gap"] + (1.0 - near["text"]) * 2.0
    ) if not near.empty else near
    matched_near["status"] = CONCILIADO

    remaining = candidates.loc[
        ~candidates["l_id"].isin(matched_near["l_id"])
        & ~candidates["b_id"].isin(matched_near["b_id"])
    ]
    far = remaining.loc[
        (remaining["abs_gap"] > tolerance) & (remaining["text"] >= config.loose_text_score)
    ]
    matched_far = _assign_one_to_one(
        far, far["abs_gap"] + (1.0 - far["text"]) * 5.0
    ) if not far.empty else far.copy()
    matched_far["status"] = DISCREPANCIA_FECHA
    pairs = pd.concat([matched_near, matched_far], ignore_index=True)
    pairs.insert(0, "match_id", np.arange(1, len(pairs) + 1, dtype=np.int64))

    left, right = ledger.copy(), bank.copy()
    left["status"], right["status"] = OMISION_BANCO, OMISION_CONTABILIDAD
    for frame in (left, right):
        frame["match_id"] = np.int64(0)
        frame["counterpart_id"] = np.int64(-1)
        frame["date_diff_days"] = pd.Series(pd.NA, index=frame.index, dtype="Int64")
        frame["text_score"] = np.nan
    if not pairs.empty:
        for pair in pairs.itertuples(index=False):
            left.loc[pair.l_id, ["status", "match_id", "counterpart_id", "date_diff_days", "text_score"]] = [
                pair.status, pair.match_id, pair.b_id, pair.date_diff, pair.text
            ]
            right.loc[pair.b_id, ["status", "match_id", "counterpart_id", "date_diff_days", "text_score"]] = [
                pair.status, pair.match_id, pair.l_id, pair.date_diff, pair.text
            ]
    for frame in (left, right):
        frame["match_id"] = frame["match_id"].astype(np.int64)
        frame["counterpart_id"] = frame["counterpart_id"].astype(np.int64)
        frame["date_diff_days"] = pd.to_numeric(frame["date_diff_days"], errors="coerce").astype("Int64")
        frame["text_score"] = pd.to_numeric(frame["text_score"], errors="coerce")

    matches = pairs.merge(
        left[["id", "date", "description"]].rename(
            columns={"id": "l_id", "date": "ledger_date", "description": "ledger_description"}
        ), on="l_id"
    ).merge(
        right[["id", "date", "description"]].rename(
            columns={"id": "b_id", "date": "bank_date", "description": "bank_description"}
        ), on="b_id"
    )
    matches = matches.rename(columns={
        "l_id": "ledger_id", "b_id": "bank_id", "date_diff": "date_diff_days",
        "text": "text_score",
    })
    keep = [
        "match_id", "status", "ledger_id", "bank_id", "ledger_date", "bank_date",
        "date_diff_days", "amount_cents", "currency", "text_score",
        "ledger_description", "bank_description",
    ]
    return left, right, matches[keep] if not matches.empty else pd.DataFrame(columns=keep)


def _build_exceptions(ledger: pd.DataFrame, bank: pd.DataFrame) -> pd.DataFrame:
    columns = [
        "id", "date", "amount_cents", "currency", "description", "reference",
        "status", "counterpart_id", "date_diff_days",
    ]
    parts = []
    for label, frame in (("CONTABILIDAD", ledger), ("BANCO", bank)):
        subset = frame.loc[frame["status"] != CONCILIADO, columns].copy()
        subset.insert(0, "source", label)
        parts.append(subset)
    exceptions = pd.concat(parts, ignore_index=True)
    exceptions["abs_amount_cents"] = exceptions["amount_cents"].abs()
    return exceptions.sort_values(
        ["status", "abs_amount_cents"], ascending=[True, False]
    ).reset_index(drop=True)


def _summarize(
    ledger: pd.DataFrame, bank: pd.DataFrame, matches: pd.DataFrame, config: ReconConfig
) -> tuple[dict[str, Any], pd.DataFrame]:
    ledger_total = int(ledger["amount_cents"].to_numpy(dtype=np.int64).sum(dtype=np.int64))
    bank_total = int(bank["amount_cents"].to_numpy(dtype=np.int64).sum(dtype=np.int64))
    unmatched_ledger = int(
        ledger.loc[ledger["status"] == OMISION_BANCO, "amount_cents"]
        .to_numpy(dtype=np.int64).sum(dtype=np.int64)
    )
    unmatched_bank = int(
        bank.loc[bank["status"] == OMISION_CONTABILIDAD, "amount_cents"]
        .to_numpy(dtype=np.int64).sum(dtype=np.int64)
    )
    gap = ledger_total - bank_total
    matched_count = int((matches["status"] == CONCILIADO).sum()) if not matches.empty else 0
    date_count = int((matches["status"] == DISCREPANCIA_FECHA).sum()) if not matches.empty else 0
    summary: dict[str, Any] = {
        "ledger_rows": int(len(ledger)),
        "bank_rows": int(len(bank)),
        "conciliado": matched_count,
        "discrepancia_fecha": date_count,
        "omision_banco": int((ledger["status"] == OMISION_BANCO).sum()),
        "omision_contabilidad": int((bank["status"] == OMISION_CONTABILIDAD).sum()),
        "match_rate_pct": 100.0 * (matched_count + date_count) / len(ledger) if len(ledger) else 0.0,
        "ledger_total_cents": ledger_total,
        "bank_total_cents": bank_total,
        "balance_gap_cents": gap,
        "omision_banco_amount_cents": unmatched_ledger,
        "omision_contabilidad_amount_cents": unmatched_bank,
        "gap_explained_cents": unmatched_ledger - unmatched_bank,
        "gap_residual_cents": gap - (unmatched_ledger - unmatched_bank),
        "reconciles": gap == unmatched_ledger - unmatched_bank,
        "date_tolerance_days": config.date_tolerance_days,
    }
    ledger_totals = ledger.groupby("currency")["amount_cents"].sum().rename("ledger_total_cents")
    bank_totals = bank.groupby("currency")["amount_cents"].sum().rename("bank_total_cents")
    by_currency = pd.concat([ledger_totals, bank_totals], axis=1).fillna(0).astype(np.int64)
    by_currency["balance_gap_cents"] = by_currency["ledger_total_cents"] - by_currency["bank_total_cents"]
    by_currency = by_currency.reset_index().replace({"currency": {"": "BASE"}})
    return summary, by_currency


class ReconciliationEngine:
    def __init__(
        self, ledger_path: Path, bank_path: Path, config: ReconConfig | None = None
    ) -> None:
        self.ledger_path = Path(ledger_path)
        self.bank_path = Path(bank_path)
        self.config = config or ReconConfig()
        self.logger = logging.getLogger(LOGGER_NAME)

    def run(self) -> ReconciliationReport:
        ledger, ledger_meta = normalize_source(self.ledger_path, "ledger", self.config)
        bank, bank_meta = normalize_source(self.bank_path, "bank", self.config)
        for meta in (ledger_meta, bank_meta):
            self.logger.info(
                "[%s] %s: encoding=%s delimiter=%r filas=%d/%d",
                meta.label, Path(meta.path).name, meta.encoding, meta.delimiter, meta.rows_valid, meta.rows_raw,
            )
            for warning in meta.warnings:
                self.logger.warning("[%s] %s", meta.label, warning)
        tagged_ledger, tagged_bank, matches = reconcile_frames(ledger, bank, self.config)
        exceptions = _build_exceptions(tagged_ledger, tagged_bank)
        summary, by_currency = _summarize(tagged_ledger, tagged_bank, matches, self.config)
        self.logger.info(
            "Conciliación: %d conciliados, %d discrepancias de fecha, %d omisiones banco, "
            "%d omisiones contabilidad | descuadre %d centavos",
            summary["conciliado"], summary["discrepancia_fecha"], summary["omision_banco"],
            summary["omision_contabilidad"], summary["balance_gap_cents"],
        )
        return ReconciliationReport(
            self.config, ledger_meta, bank_meta, tagged_ledger, tagged_bank,
            matches, exceptions, by_currency, summary,
        )
