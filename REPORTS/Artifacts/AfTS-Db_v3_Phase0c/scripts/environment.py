"""0c environment record (not a data check)."""

from __future__ import annotations

from common import RESULTS, SEED, ensure_results, environment_summary


def main() -> None:
    ensure_results()
    result = environment_summary()
    lines = [
        f"generated_utc: {result['generated_utc']}",
        f"os_platform: {result['os_platform']}",
        f"python_executable: {result['python_executable']}",
        f"python_version: {result['python_version']}",
        f"seed: {SEED}",
        "packages:",
    ]
    lines += [f"  {k}: {v}" for k, v in result["packages"].items()]
    (RESULTS / "environment.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(RESULTS / "environment.txt")


if __name__ == "__main__":
    main()
