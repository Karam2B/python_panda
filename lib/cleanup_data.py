"""Simplify raw EPA AQS annual-by-CBSA JSON (see ``3.cleanup_data.ipynb``)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# Accepted API parameter codes (see notebook).
TARGET_PARAM_CODES = frozenset({"42101", "44201", "85101"})

# Labels written to cleaned JSON (per notebook example).
PARAM_CODE_TO_LABEL: dict[str, str] = {
    "42101": "CO",
    "44201": "Ozone",
    "85101": "PM10",
}

# API ``parameter`` strings that map to the same codes when ``parameter_code`` is absent.
_PARAM_NAME_TO_CODE: dict[str, str] = {
    "Carbon monoxide": "42101",
    "Ozone": "44201",
    "PM10 - LC": "85101",
}

# Metro display name for ``metro_name`` (seven CBSAs in the study).
CBSA_METRO_NAME: dict[str, str] = {
    "31080": "LA",
    "16980": "Chicago",
    "23420": "Frenso",
    "41620": "Salt_lake_city",
    "26420": "Houston",
    "27220": "Jackson",
    "37980": "Pittsburgh",
}

_METRO_SORT_ORDER = {code: i for i, code in enumerate(CBSA_METRO_NAME)}

_PARAM_SORT_ORDER = {label: i for i, label in enumerate(["CO", "Ozone", "PM10"])}

_RAW_FILE = re.compile(r"^\d{5}_\d{4}\.json$")
_FILENAME_CBSA = re.compile(r"^(\d{5})_\d{4}\.json$")

# Every cleaned row must have exactly these keys (no legacy ``site`` field).
_OUTPUT_KEYS = frozenset({"year", "metro_name", "parameter", "mean", "std"})


def _validate_clean_records(records: list[dict[str, Any]]) -> None:
    for i, rec in enumerate(records):
        if set(rec) != _OUTPUT_KEYS:
            raise ValueError(
                f"cleanup_data internal error: record {i} has keys {sorted(rec)!r}; "
                f"expected exactly {_OUTPUT_KEYS!r}. Restart the Jupyter kernel if you "
                f"still see old output from a cached import."
            )


def _cbsa_from_filename(name: str) -> str | None:
    """CBSA code from a raw file name ``#####_YYYY.json``, if it matches."""
    m = _FILENAME_CBSA.match(name)
    return m.group(1) if m else None


def _param_code(row: dict[str, Any]) -> str | None:
    """Resolve row to a canonical parameter code, or None if not a target pollutant."""
    raw = row.get("parameter_code")
    if raw is not None:
        code = str(raw).strip()
        if code in TARGET_PARAM_CODES:
            return code
    name = row.get("parameter")
    if isinstance(name, str):
        return _PARAM_NAME_TO_CODE.get(name.strip())
    return None


def _group_key(
    row: dict[str, Any],
    *,
    default_cbsa: str | None,
) -> tuple[str, Any, str] | None:
    year = row.get("year")
    pcode = _param_code(row)
    if year is None or pcode is None:
        return None
    raw_cbsa = row.get("cbsa_code")
    cbsa_str: str | None = None
    if raw_cbsa is not None:
        s = str(raw_cbsa).strip()
        if s:
            cbsa_str = s
    if cbsa_str is None and default_cbsa is not None:
        cbsa_str = default_cbsa.strip() or None
    if cbsa_str is None or cbsa_str not in CBSA_METRO_NAME:
        return None
    return (cbsa_str, year, pcode)


def clean_up_raw_payload(
    payload: dict[str, Any],
    *,
    default_cbsa: str | None = None,
) -> list[dict[str, Any]]:
    """Turn a loaded raw API document (``Header`` + ``Data``) into cleaned records.

    For each metro (CBSA), year, and pollutant, averages ``arithmetic_mean`` and
    ``standard_deviation`` **across all raw rows** (all stations and methods) in
    that bucket — one output row per (metro, year, pollutant).

    ``default_cbsa`` should be the five-digit code from the raw filename
    (``#####_YYYY.json``) when rows omit ``cbsa_code``, so rows still roll up to
    one of the seven metros.
    """
    rows = payload.get("Data") or []
    buckets: dict[tuple[str, Any, str], dict[str, Any]] = {}

    for row in rows:
        if not isinstance(row, dict):
            continue
        key = _group_key(row, default_cbsa=default_cbsa)
        if key is None:
            continue
        bucket = buckets.setdefault(key, {"means": [], "stds": []})

        am = row.get("arithmetic_mean")
        if am is not None:
            try:
                bucket["means"].append(float(am))
            except (TypeError, ValueError):
                pass

        sd = row.get("standard_deviation")
        if sd is not None:
            try:
                bucket["stds"].append(float(sd))
            except (TypeError, ValueError):
                pass

    out: list[dict[str, Any]] = []
    for key in sorted(
        buckets.keys(),
        key=lambda k: (int(k[1]), _METRO_SORT_ORDER[k[0]], _PARAM_SORT_ORDER[PARAM_CODE_TO_LABEL[k[2]]]),
    ):
        cbsa_str, year, pcode = key
        b = buckets[key]
        means: list[float] = b["means"]
        stds: list[float] = b["stds"]
        if not means:
            continue
        mean_val = sum(means) / len(means)
        std_val = sum(stds) / len(stds) if stds else None
        out.append(
            {
                "year": str(int(year)),
                "metro_name": CBSA_METRO_NAME[cbsa_str],
                "parameter": PARAM_CODE_TO_LABEL[pcode],
                "mean": mean_val,
                "std": std_val,
            }
        )
    _validate_clean_records(out)
    return out


def clean_up_data(
    input_path: Path | str,
    output_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """
    Read one raw ``{cbsa}_{year}.json`` file, keep target pollutants (42101, 44201, 85101),
    aggregate across all stations in that file.

    Output objects: ``year``, ``metro_name``, ``parameter`` (CO / Ozone / PM10),
    ``mean``, ``std`` (``std`` may be null).
    """
    input_path = Path(input_path)
    with input_path.open(encoding="utf-8") as f:
        payload = json.load(f)
    cleaned = clean_up_raw_payload(
        payload,
        default_cbsa=_cbsa_from_filename(input_path.name),
    )
    if output_path is not None:
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as f:
            json.dump(cleaned, f, indent=2)
    return cleaned


def clean_up_data_dir(
    data_dir: Path | str,
    output_path: Path | str,
) -> list[dict[str, Any]]:
    """Run :func:`clean_up_data` on every ``#####_YYYY.json`` file in ``data_dir`` and merge."""
    data_dir = Path(data_dir)
    combined: list[dict[str, Any]] = []
    for path in sorted(data_dir.iterdir()):
        if not path.is_file() or not _RAW_FILE.match(path.name):
            continue
        with path.open(encoding="utf-8") as f:
            payload = json.load(f)
        combined.extend(
            clean_up_raw_payload(payload, default_cbsa=_cbsa_from_filename(path.name)),
        )

    combined.sort(
        key=lambda r: (
            int(r["year"]),
            list(CBSA_METRO_NAME.values()).index(r["metro_name"]),
            _PARAM_SORT_ORDER[r["parameter"]],
        ),
    )
    _validate_clean_records(combined)
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        json.dump(combined, f, indent=2)
    return combined


def module_lib_dir() -> Path:
    """Directory that contains this file (expects a ``data/`` folder next to it)."""
    return Path(__file__).resolve().parent
