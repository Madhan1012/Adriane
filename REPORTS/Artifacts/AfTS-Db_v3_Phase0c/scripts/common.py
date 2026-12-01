"""Shared read-only helpers for AfTS-Db v3 Phase 0c checks."""

from __future__ import annotations

import csv
import json
import math
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import pyogrio


def find_project_root(start: Path) -> Path:
    for candidate in [start, *start.parents]:
        if (candidate / "data" / "raw" / "afts-db").is_dir():
            return candidate
    raise RuntimeError("Could not locate project root containing data/raw/afts-db")


ROOT = find_project_root(Path(__file__).resolve().parent)
DATA_DIR = ROOT / "data" / "raw" / "afts-db"
ARTIFACT_DIR = ROOT / "REPORTS" / "Artifacts" / "AfTS-Db_v3_Phase0c"
RESULTS = ARTIFACT_DIR / "results"
PHASE0B_RESULTS = ROOT / "REPORTS" / "Artifacts" / "AfTS-Db_v3_Phase0b" / "results"
PHASE0_RESULTS = ROOT / "REPORTS" / "Artifacts" / "AfTS-Db_v3_Phase0" / "results"
SEED = 20261201
FREIGHT_USAGE = {"freight", "freight/passenger"}
HIGH_ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary"}
HIGH_ROAD_CLASSES_WITH_TERTIARY = HIGH_ROAD_CLASSES | {"tertiary"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_results() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)


def jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    return str(value)


def write_json(name: str, obj: Any) -> Path:
    ensure_results()
    path = RESULTS / name
    path.write_text(json.dumps(jsonable(obj), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def flatten(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (list, tuple, set)):
        return "; ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(jsonable(value), ensure_ascii=False)
    return value


def write_csv(name: str, rows: Iterable[dict[str, Any]], fieldnames: list[str] | None = None) -> Path:
    ensure_results()
    rows = list(rows)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    path = RESULTS / name
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: flatten(v) for k, v in row.items()})
    return path


def read_columns(
    file_name: str,
    layer: str,
    columns: list[str] | None = None,
    read_geometry: bool = False,
) -> pd.DataFrame:
    kwargs: dict[str, Any] = {
        "layer": layer,
        "read_geometry": read_geometry,
    }
    if columns is not None:
        kwargs["columns"] = columns
    return pyogrio.read_dataframe(DATA_DIR / file_name, **kwargs)


def as_str(series: pd.Series) -> pd.Series:
    return series.astype(str)


def numeric_summary(series: pd.Series) -> dict[str, Any]:
    values = pd.to_numeric(series, errors="coerce").dropna().astype(float)
    if values.empty:
        return {
            "non_null": 0,
            "null_or_non_numeric": int(len(series)),
            "min": None,
            "median": None,
            "max": None,
        }
    return {
        "non_null": int(len(values)),
        "null_or_non_numeric": int(len(series) - len(values)),
        "min": float(values.min()),
        "median": float(values.median()),
        "max": float(values.max()),
    }


def non_null_pct(series: pd.Series) -> float:
    return float(series.notna().mean() * 100) if len(series) else 0.0


def value_counts(series: pd.Series) -> list[dict[str, Any]]:
    counts = series.fillna("UNKNOWN").value_counts(dropna=False)
    return [{"value": str(k), "count": int(v)} for k, v in counts.items()]


def metadata_index() -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    workbook = load_workbook(DATA_DIR / "METADATA.xlsx", read_only=True, data_only=True)
    rows = []
    for sheet in workbook.sheetnames:
        ws = workbook[sheet]
        for row in ws.iter_rows():
            for cell in row:
                if cell.value is None:
                    continue
                rows.append(
                    {
                        "sheet": sheet,
                        "row": int(cell.row),
                        "cell": f"{cell.column_letter}{cell.row}",
                        "value": str(cell.value).strip(),
                    }
                )
    workbook.close()
    return rows


def metadata_lookup(column: str, meta_rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    target = column.strip().lower()
    for item in meta_rows:
        value = str(item["value"]).strip().lower()
        if value == target or value == target.replace("_", " "):
            return item
    return None


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def environment_summary() -> dict[str, Any]:
    import importlib.metadata
    import sys

    versions = {}
    for name in ("pandas", "geopandas", "pyogrio", "shapely", "openpyxl", "networkx", "numpy", "scipy"):
        try:
            versions[name] = importlib.metadata.version(name)
        except Exception as exc:
            versions[name] = f"UNKNOWN ({type(exc).__name__})"
    return {
        "generated_utc": utc_now(),
        "os_platform": platform.platform(),
        "python_executable": sys.executable,
        "python_version": sys.version.replace("\n", " "),
        "packages": versions,
        "seed": SEED,
    }
