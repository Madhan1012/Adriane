# Agent Operating Instructions — Ariadne

Read this file at the start of every session before making any changes or running commands.

## Mandatory Ground Rules

1. **Conda environment (`adr`):** Only use the conda environment `adr` (`conda run -n adr python ...`) to run any Python scripts.
2. **No unwanted artifacts or temp files:** Do not create unnecessary scratch files, temporary files, or extra artifacts in the repository. Only create files that are explicitly requested or directly part of the deliverable.
3. **Agent progress log:** After each significant milestone or time interval, update `REPORTS/AGENT/session_log.md` with a concise record of what was done, decisions made, and current state.
4. **User progress report:** After every session, create or update a human-readable report in `REPORTS/User/` so the user can easily understand the current progress.
5. **Claude prompt tasks (CPU vs GPU split):**
   - When the user pastes a prompt from Claude requesting analysis or answers:
     - Write scripts to run on **CPU** if the workload is small/lightweight.
     - Write scripts to run on **GPU** (or high-RAM/CPU headroom) if the workload is heavy, **and** create a handoff file (`REPORTS/AGENT/<task>_handoff.md`) with exact run instructions for the other (GPU) machine.
   - Save the final answers for Claude in `REPORTS/Claude/<file_name>` in `.md` or `.txt` format.
6. **User runs scripts:** Whenever a script needs to be executed, provide the exact command for the user to run. **Do not** execute and monitor long-running/script runtimes yourself.
7. **Source of truth for instructions:** Keep this file (`REPORTS/AGENT/INSTRUCTION.md`) up to date whenever ground rules change.
8. **No destructive shell/bash commands:** Never run destructive commands (e.g., `rm -rf`, `git reset --hard`, `git clean -fd`, overwriting raw data, force-pushing, or deleting user files).

## Project Data & Engineering Invariants

- **Raw data is strictly read-only:** Never clean, modify, reproject, overwrite, or delete anything under `data/raw/afts-db/`.
- **Reproducibility:** Use fixed seed `20261201` across scripts unless explicitly specified otherwise.
- **Facts only in Claude answers:** State exact numbers and literal criteria for YES/NO answers. Mark unknown values `UNKNOWN` and inferences `INFERRED` with evidence.
- **Graph tooling:** Do not use NetworkX on the full road network (~2.2M edges); use `scipy.sparse`, `igraph`, or GPU-accelerated `pylibcugraph`/`cupy` on the GPU machine.
- **No parameter tuning after seeing results:** Freeze parameter tables before running experiments.
