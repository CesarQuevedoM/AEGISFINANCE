"""Defensive CSV/Excel ingestion and locale-aware normalization."""
from __future__ import annotations

import csv
import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


def norm_text(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.lower().strip()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text)).strip()


def _read_csv(path: Path, hints: Iterable[str]) -> tuple[pd.DataFrame, str, str]:
    raw_bytes = path.read_bytes()
    if not raw_bytes:
        raise ValueError(f"Archivo vacío: {path}")
    decoded: tuple[str, str] | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = (raw_bytes.decode(encoding), encoding)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        raise ValueError(f"No se pudo detectar el encoding de {path}")
    text, encoding = decoded
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"Archivo sin filas: {path}")
    candidates = [",", ";", "\t", "|"]
    try:
        guessed = csv.Sniffer().sniff("\n".join(lines[:10]), delimiters=";,|\t,").delimiter
        candidates.insert(0, guessed)
    except csv.Error:
        pass

    hint_set = {norm_text(item) for item in hints}
    scored: list[tuple[int, int, str]] = []
    for delimiter in dict.fromkeys(candidates):
        try:
            header = next(csv.reader([lines[0]], delimiter=delimiter))
        except (csv.Error, StopIteration):
            continue
        normalized = [norm_text(cell) for cell in header]
        score = sum(1 for cell in normalized if cell in hint_set)
        scored.append((score, len(header), delimiter))
    if not scored:
        raise ValueError(f"No se pudo detectar delimitador: {path}")
    _, width, delimiter = max(scored, key=lambda item: (item[0], item[1]))
    if width < 2:
        raise ValueError(f"No se detectaron columnas en {path}")
    try:
        frame = pd.read_csv(
            path, sep=delimiter, encoding=encoding, engine="python",
            on_bad_lines="error", dtype=object, skipinitialspace=True,
        )
    except pd.errors.ParserError as exc:
        raise ValueError(
            f"El CSV contiene filas malformadas; no se descartó ninguna fila: {path}"
        ) from exc
    return frame, encoding, delimiter


def read_table(path: Path, hints: Iterable[str] = ()) -> tuple[pd.DataFrame, str, str]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"No existe el archivo de entrada: {path}")
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xlsm", ".xls"}:
        frame = pd.read_excel(path, dtype=object)
        return frame, "binary", "excel"
    if suffix not in {".csv", ".txt"}:
        raise ValueError(f"Formato no soportado: {suffix or '(sin extensión)'}")
    frame, encoding, delimiter = _read_csv(path, hints)
    # Normalize headers with a BOM or surrounding whitespace without altering
    # the user's source file.
    frame.columns = [str(column).lstrip("\ufeff").strip() for column in frame.columns]
    return frame, encoding, delimiter


def _decimal_locale(value: object) -> Decimal | None:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (float, np.floating)) and not np.isfinite(value):
        return None
    if isinstance(value, (int, np.integer)):
        return Decimal(int(value))
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text or text.lower() in {"nan", "none", "null", "-"}:
        return None
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = re.sub(r"[^0-9,.\-+]", "", text)
    if not text or text in {"-", "+", ".", ","}:
        return None
    # The rightmost punctuation is the decimal separator when both occur;
    # repeated punctuation is treated as thousands grouping.
    if "," in text and "." in text:
        decimal_sep = "," if text.rfind(",") > text.rfind(".") else "."
        thousands_sep = "." if decimal_sep == "," else ","
        text = text.replace(thousands_sep, "").replace(decimal_sep, ".")
    elif "," in text:
        pieces = text.split(",")
        text = "".join(pieces) if len(pieces) > 2 or len(pieces[-1]) == 3 else ".".join(pieces)
    elif text.count(".") > 1:
        pieces = text.split(".")
        text = "".join(pieces) if len(pieces[-1]) == 3 else ".".join(pieces[:-1]) + "." + pieces[-1]
    try:
        result = Decimal(text)
    except InvalidOperation:
        return None
    return -abs(result) if negative else result


def to_numeric_locale(values: pd.Series) -> pd.Series:
    parsed = values.map(_decimal_locale)
    return pd.to_numeric(parsed.map(lambda val: float(val) if val is not None else np.nan), errors="coerce")


def to_cents_locale(values: pd.Series) -> pd.Series:
    """Parse monetary values to nullable integer cents without float arithmetic."""
    parsed = values.map(_decimal_locale)
    minimum, maximum = np.iinfo(np.int64).min, np.iinfo(np.int64).max

    def convert(value: Decimal | None) -> object:
        if value is None:
            return pd.NA
        try:
            quantized = (value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        except InvalidOperation:
            return pd.NA
        if quantized < minimum or quantized > maximum:
            return pd.NA
        return int(quantized)

    cents = parsed.map(convert)
    return pd.to_numeric(cents, errors="coerce").astype("Int64")


def parse_dates(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, errors="coerce", dayfirst=True, format="mixed")
    iso_mask = values.astype("string").str.match(r"^\s*\d{4}[-/]\d{1,2}[-/]\d{1,2}", na=False)
    if iso_mask.any():
        parsed.loc[iso_mask] = pd.to_datetime(
            values.loc[iso_mask], errors="coerce", dayfirst=False, format="mixed"
        )
    return parsed.dt.normalize()
