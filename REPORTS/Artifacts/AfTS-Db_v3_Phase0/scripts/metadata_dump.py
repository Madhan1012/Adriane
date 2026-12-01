"""Task 2: complete, read-only dump of METADATA.xlsx to Markdown and CSV."""

from __future__ import annotations

from openpyxl import load_workbook

from common import DATA_DIR, OUT_DIR, utc_now, write_csv


def clean(value):
    if value is None:
        return ""
    text = str(value)
    return text.replace("|", "\\|").replace("\n", "\\n").replace("\r", "\\r")


def main() -> None:
    path = DATA_DIR / "METADATA.xlsx"
    wb = load_workbook(path, data_only=False, read_only=False)
    wb_cached = load_workbook(path, data_only=True, read_only=False)

    md: list[str] = [
        "# METADATA.xlsx complete dump",
        "",
        f"Generated UTC: {utc_now()}",
        "",
        f"Source: `{path}`",
        "",
        "This dump is read-only. All sheet names, dimensions, merged ranges, hidden rows/columns,",
        "defined names, comments, hyperlinks, formulas and cached values are listed below.",
        "Empty cells inside each sheet's declared dimension are not listed individually.",
        "",
        "## Workbook",
        "",
        f"- Sheet count: {len(wb.sheetnames)}",
        f"- Sheet names: {', '.join(wb.sheetnames)}",
        f"- Defined names: {', '.join(sorted(wb.defined_names)) or 'NONE'}",
        f"- Workbook properties: creator={clean(wb.properties.creator)}; lastModifiedBy={clean(wb.properties.lastModifiedBy)}; created={clean(wb.properties.created)}; modified={clean(wb.properties.modified)}",
        "",
    ]

    cell_rows = []
    for ws in wb.worksheets:
        cached_ws = wb_cached[ws.title]
        hidden_rows = [idx for idx, dim in ws.row_dimensions.items() if dim.hidden]
        hidden_cols = [key for key, dim in ws.column_dimensions.items() if dim.hidden]
        md.extend(
            [
                f"## Sheet: `{ws.title}`",
                "",
                f"- State: {ws.sheet_state}",
                f"- Dimensions: {ws.calculate_dimension()} (max_row={ws.max_row}, max_column={ws.max_column})",
                f"- Freeze panes: {ws.freeze_panes or 'NONE'}",
                f"- Merged ranges: {', '.join(str(r) for r in ws.merged_cells.ranges) or 'NONE'}",
                f"- Hidden rows: {hidden_rows or 'NONE'}",
                f"- Hidden columns: {hidden_cols or 'NONE'}",
                f"- Auto filter: {ws.auto_filter.ref or 'NONE'}",
                "",
                "| Cell | Type | Value / formula | Cached value | Comment | Hyperlink |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in ws.iter_rows():
            for cell in row:
                value = cell.value
                cached = cached_ws[cell.coordinate].value
                comment = cell.comment.text if cell.comment else None
                hyperlink = cell.hyperlink.target if cell.hyperlink else None
                if value is None and cached is None and comment is None and hyperlink is None:
                    continue
                cell_rows.append(
                    {
                        "sheet": ws.title,
                        "cell": cell.coordinate,
                        "data_type": cell.data_type,
                        "value_or_formula": value,
                        "cached_value": cached,
                        "comment": comment,
                        "hyperlink": hyperlink,
                    }
                )
                md.append(
                    f"| {clean(cell.coordinate)} | {clean(cell.data_type)} | {clean(value)} | {clean(cached)} | {clean(comment)} | {clean(hyperlink)} |"
                )
        md.append("")

    out_md = OUT_DIR / "metadata_dump.md"
    out_md.write_text("\n".join(md) + "\n", encoding="utf-8")
    out_csv = write_csv(
        "metadata_cells.csv",
        cell_rows,
        ["sheet", "cell", "data_type", "value_or_formula", "cached_value", "comment", "hyperlink"],
    )
    print(out_md)
    print(out_csv)
    print(f"non_empty_cells={len(cell_rows)} sheets={len(wb.sheetnames)}")


if __name__ == "__main__":
    main()
