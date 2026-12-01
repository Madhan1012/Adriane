"""Task 1: inventory Phase 0 inputs, verify checksums, and record the environment."""

from __future__ import annotations

from pathlib import Path

from common import DATA_DIR, EXPECTED_MD5, OUT_DIR, environment_lines, md5sum, utc_now, write_csv, write_json


def main() -> None:
    rows = []
    checksum_map = {}
    for path in sorted(DATA_DIR.iterdir()):
        if not path.is_file():
            continue
        actual = md5sum(path)
        expected = EXPECTED_MD5.get(path.name, "UNKNOWN")
        status = "MATCH" if actual == expected else ("MISMATCH" if expected != "UNKNOWN" else "NO_EXPECTED_VALUE")
        row = {
            "file": path.name,
            "size_bytes": path.stat().st_size,
            "mtime_utc": utc_now_from_timestamp(path.stat().st_mtime),
            "md5_actual": actual,
            "md5_expected": expected,
            "md5_status": status,
        }
        rows.append(row)
        checksum_map[path.name] = row

    write_csv("file_inventory.csv", rows, list(rows[0].keys()))
    write_json("file_inventory.json", {"generated_utc": utc_now(), "files": checksum_map})

    lines = environment_lines()
    lines.extend(
        [
            f"data_dir: {DATA_DIR}",
            "data_write_policy: read-only; Phase 0 scripts do not write to data_dir",
            "files:",
            "  name | size_bytes | mtime_utc | md5_actual | md5_expected | status",
        ]
    )
    for row in rows:
        lines.append(
            "  {file} | {size_bytes} | {mtime_utc} | {md5_actual} | {md5_expected} | {md5_status}".format(**row)
        )
    expected_names = sorted(EXPECTED_MD5)
    actual_names = sorted(row["file"] for row in rows)
    lines.append(f"expected_file_count: {len(expected_names)}")
    lines.append(f"actual_file_count: {len(actual_names)}")
    lines.append(f"missing_files: {', '.join(sorted(set(expected_names) - set(actual_names))) or 'NONE'}")
    lines.append(f"extra_files: {', '.join(sorted(set(actual_names) - set(expected_names))) or 'NONE'}")
    lines.append(f"all_md5_match: {all(row['md5_status'] == 'MATCH' for row in rows)}")
    path = OUT_DIR / "environment.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(path)


def utc_now_from_timestamp(timestamp: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    main()
