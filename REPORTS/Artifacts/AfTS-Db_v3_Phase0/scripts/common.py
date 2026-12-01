"""Shared read-only helpers for AfTS-Db v3 Phase 0 inspection scripts."""

from __future__ import annotations

import csv
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import pyogrio

def find_project_root(start: Path) -> Path:
    for candidate in [start, *start.parents]:
        if (candidate / "data" / "raw" / "afts-db").is_dir():
            return candidate
    raise RuntimeError("Could not locate project root containing data/raw/afts-db")


ROOT = find_project_root(Path(__file__).resolve().parent)
DATA_DIR = ROOT / "data" / "raw" / "afts-db"
ARTIFACT_DIR = ROOT / "REPORTS" / "Artifacts" / "AfTS-Db_v3_Phase0"
OUT_DIR = ARTIFACT_DIR / "results"
SEED = 20261201

EXPECTED_MD5 = {
    "africa_airport_network.gpkg": "f7cc52ae43183825c2ab9e7ca753d93e",
    "africa_airport_ourairport.gpkg": "7198252a86cb9f53c54f08b3a63a8131",
    "africa_corridors_costs.csv": "84109a246a1011e8572c60925321586a",
    "africa_iww_network.gpkg": "05eb9309407af42a0375eec27ce5f2c9",
    "africa_maritime_network.gpkg": "6ab2a3c7a1e073ca807973b0f9c2143f",
    "africa_multimodal.gpkg": "5d49a52df057ee82e33d6f974029e0a6",
    "africa_rails_costs.csv": "5e4c6234c5c90260536c6f03093afc87",
    "africa_railways_network.gpkg": "f243222394e1db6a5f719f34570a92a9",
    "africa_roads_network.gpkg": "36d858f938395f7fbfc270e35977f56c",
    "METADATA.xlsx": "4b8ce35d0336256aa6bf861a3959eaaf",
}

ROAD_FILE = "africa_roads_network.gpkg"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def md5sum(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(name: str, obj: Any) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return path


def write_csv(name: str, rows: Iterable[dict[str, Any]], fieldnames: list[str] | None = None) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / name
    rows = list(rows)
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: flatten(v) for k, v in row.items()})
    return path


def flatten(value: Any) -> Any:
    if isinstance(value, (list, tuple, set)):
        return "; ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if value is None:
        return ""
    return value


def jsonable(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    return str(value)


def layer_names(path: Path) -> list[str]:
    return [str(v) for v in pyogrio.list_layers(path)[:, 0].tolist()]


def read_layer(path: Path, layer: str, rows: int | None = None) -> gpd.GeoDataFrame:
    kwargs: dict[str, Any] = {"filename": path, "layer": layer}
    if rows is not None:
        kwargs["rows"] = rows
    return gpd.read_file(**kwargs)


def layer_info(path: Path, layer: str) -> dict[str, Any]:
    info = pyogrio.read_info(path, layer=layer)
    fields = info.get("fields")
    dtypes = info.get("dtypes")
    field_map = (
        {str(k): str(v) for k, v in zip(fields, dtypes)}
        if fields is not None and dtypes is not None
        else {}
    )
    return {
        "geometry_type": jsonable(info.get("geometry_type")),
        "crs": str(info.get("crs")),
        "features": int(info.get("features")) if info.get("features") is not None else None,
        "fields": field_map,
        "total_bounds": [float(v) for v in info["total_bounds"]] if info.get("total_bounds") is not None else None,
    }


def numeric_summary(series: Any) -> dict[str, Any]:
    import numpy as np
    import pandas as pd

    s = pd.to_numeric(series, errors="coerce").astype(float)
    valid = s.dropna()
    out: dict[str, Any] = {
        "non_null": int(valid.size),
        "null_or_non_numeric": int(len(s) - valid.size),
        "zeros": int((valid == 0).sum()),
        "negative": int((valid < 0).sum()),
    }
    if not valid.empty:
        out.update(
            {
                "min": float(valid.min()),
                "p25": float(valid.quantile(0.25)),
                "median": float(valid.median()),
                "p75": float(valid.quantile(0.75)),
                "max": float(valid.max()),
                "mean": float(valid.mean()),
            }
        )
    return out


def value_summary(series: Any, top_n: int = 15) -> dict[str, Any]:
    import pandas as pd

    s = series
    valid = s.dropna()
    counts = valid.value_counts(dropna=True)
    return {
        "non_null": int(valid.size),
        "null": int(s.isna().sum()),
        "distinct": int(valid.nunique(dropna=True)),
        "top_values": [
            {"value": str(k), "count": int(v)}
            for k, v in counts.head(top_n).items()
        ],
    }


def column_summary(gdf: Any, sample_rows: int | None = None) -> dict[str, Any]:
    import pandas as pd

    columns: dict[str, Any] = {}
    for col in gdf.columns:
        series = gdf[col]
        if col == gdf.geometry.name:
            geom_types = series.dropna().geom_type.value_counts()
            columns[col] = {
                "dtype": str(series.dtype),
                "non_null": int(series.notna().sum()),
                "null": int(series.isna().sum()),
                "geometry_types": {str(k): int(v) for k, v in geom_types.items()},
            }
            continue
        item: dict[str, Any] = {
            "dtype": str(series.dtype),
            "summary": value_summary(series),
        }
        try:
            numeric = pd.api.types.is_numeric_dtype(series)
        except Exception:
            numeric = False
        if numeric:
            item["numeric"] = numeric_summary(series)
        columns[col] = item
    return columns


def python_package_versions() -> dict[str, str]:
    import importlib.metadata

    names = [
        "pandas",
        "geopandas",
        "pyogrio",
        "shapely",
        "openpyxl",
        "networkx",
        "numpy",
    ]
    versions = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except Exception as exc:
            versions[name] = f"UNKNOWN ({type(exc).__name__})"
    return versions


def environment_lines() -> list[str]:
    import sys

    lines = [
        f"generated_utc: {utc_now()}",
        f"os_platform: {platform.platform()}",
        f"os_release: {platform.uname().release}",
        f"machine: {platform.machine()}",
        f"processor: {platform.processor() or 'UNKNOWN'}",
        f"python_executable: {sys.executable}",
        f"python_version: {sys.version.replace(chr(10), ' ')}",
        "packages:",
    ]
    for name, version in python_package_versions().items():
        lines.append(f"  {name}: {version}")
    lines.append(f"phase0_random_seed: {SEED}")
    return lines
