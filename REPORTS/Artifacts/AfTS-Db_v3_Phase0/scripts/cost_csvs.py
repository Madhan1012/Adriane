"""Task 6: read-only structural and numeric inspection of the two cost CSVs."""

from __future__ import annotations

import pandas as pd

from common import DATA_DIR, OUT_DIR, numeric_summary, utc_now, value_summary, write_csv, write_json

FILES = ["africa_corridors_costs.csv", "africa_rails_costs.csv"]


def main() -> None:
    summaries = {}
    head_rows = []
    column_rows = []
    for name in FILES:
        path = DATA_DIR / name
        df = pd.read_csv(path)
        summary = {
            "file": name,
            "shape": {"rows": int(df.shape[0]), "columns": int(df.shape[1])},
            "columns": list(df.columns),
            "dtypes": {str(k): str(v) for k, v in df.dtypes.items()},
            "source_header_evidence": [
                c for c in df.columns if any(token in c.lower() for token in ("cost", "investment", "capital", "om"))
            ],
            "columns": list(df.columns),
            "column_summaries": {},
        }
        for col in df.columns:
            series = df[col]
            col_summary = {
                "dtype": str(series.dtype),
                "values": value_summary(series, top_n=10),
            }
            if pd.api.types.is_numeric_dtype(series):
                col_summary["numeric"] = numeric_summary(series)
            summary["column_summaries"][str(col)] = col_summary
            column_rows.append(
                {
                    "file": name,
                    "column": str(col),
                    "dtype": str(series.dtype),
                    "non_null": int(series.notna().sum()),
                    "null": int(series.isna().sum()),
                    "distinct": int(series.nunique(dropna=True)),
                    "numeric_summary": col_summary.get("numeric", ""),
                    "top_values": col_summary["values"]["top_values"],
                }
            )
        for _, row in df.head(10).iterrows():
            head_rows.append({"file": name, **{str(k): v for k, v in row.items()}})
        summaries[name] = summary

    write_json("cost_csv_summary.json", {"generated_utc": utc_now(), "files": summaries})
    write_csv("cost_csv_columns.csv", column_rows)
    write_csv("cost_csv_head.csv", head_rows)
    for name, summary in summaries.items():
        print(name, summary["shape"], "header_evidence=", summary["source_header_evidence"])


if __name__ == "__main__":
    main()
