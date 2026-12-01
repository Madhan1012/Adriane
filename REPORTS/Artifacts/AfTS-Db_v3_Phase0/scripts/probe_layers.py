"""List GeoPackage layers, CRS, feature counts, and columns for Phase 0 probing."""

from __future__ import annotations

import json

import pyogrio

from common import DATA_DIR, OUT_DIR

DATA = DATA_DIR
OUT = OUT_DIR / "probe_layers.json"
OUT.parent.mkdir(parents=True, exist_ok=True)

probe = {}
for path in sorted(DATA.glob("*.gpkg")):
    if path.name == "africa_roads_network.gpkg":
        layers = pyogrio.list_layers(path)
        info = {}
        for layer in layers[:, 0].tolist():
            meta = pyogrio.read_info(path, layer=layer)
            fields = meta.get("fields")
            dtypes = meta.get("dtypes")
            field_map = (
                {str(k): str(v) for k, v in zip(fields, dtypes)}
                if fields is not None and dtypes is not None
                else {}
            )
            info[layer] = {
                "geometry_type": meta.get("geometry_type"),
                "crs": str(meta.get("crs")),
                "features": meta.get("features"),
                "fields": field_map,
                "meta_keys": sorted(map(str, meta.keys())),
            }
    else:
        layers = pyogrio.list_layers(path)
        info = {}
        for layer in layers[:, 0].tolist():
            gdf = __import__("geopandas").read_file(path, layer=layer, rows=5)
            info[layer] = {
                "geometry_type": gdf.geometry.geom_type.dropna().unique().tolist(),
                "crs": str(gdf.crs),
                "columns": {str(k): str(v) for k, v in gdf.dtypes.items()},
            }
    probe[path.name] = info

OUT.write_text(json.dumps(probe, indent=2, ensure_ascii=False, default=str))
print(OUT)
