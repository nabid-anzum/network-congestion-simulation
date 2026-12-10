import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
evidence = repo / "evidence"
work = Path(sys.argv[1]).resolve()
runs = work / "runs"
sim = work / "build-src/simulation"
mm = work / "toolchain/bin/micromamba"
prefix = work / "toolchain/legacy"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

smoke = runs / "smoke"
smoke.mkdir(exist_ok=False)

for name in ("topology.txt", "flow.txt", "trace.txt"):
    shutil.copyfile(evidence / "smoke" / name, smoke / name)

for algorithm in ("dcqcn", "timely", "hpcc"):
    case = smoke / algorithm
    case.mkdir()

    original = evidence / "smoke" / algorithm / "config.txt"

    changes = {
        "TOPOLOGY_FILE": smoke / "topology.txt",
        "FLOW_FILE": smoke / "flow.txt",
        "TRACE_FILE": smoke / "trace.txt",
        "TRACE_OUTPUT_FILE": case / "trace.bin",
        "FCT_OUTPUT_FILE": case / "fct.txt",
        "PFC_OUTPUT_FILE": case / "pfc.txt",
        "QLEN_MON_FILE": case / "qlen.txt",
    }

    seen = set()
    lines = []

    for line in original.read_text().splitlines():
        parts = line.split(maxsplit=1)

        if parts and parts[0] in changes:
            key = parts[0]
            line = f"{key} {changes[key]}"
            seen.add(key)

        lines.append(line)

    assert seen == set(changes)

    config = case / "config.txt"
    config.write_text("\n".join(lines) + "\n")

    print("Replaying smoke test:", algorithm, flush=True)

    command = [
        "timeout", "--kill-after=10s", "5m",
        str(mm), "--no-rc", "run",
        "--prefix", str(prefix),
        "python", "waf", "-j2", "--run",
        f"scratch/third {config}",
    ]

    with (case / "simulation.log").open("w") as log:
        result = subprocess.run(
            command, cwd=sim,
            stdout=log, stderr=subprocess.STDOUT
        )

    if result.returncode:
        print((case / "simulation.log").read_text()[-6000:])
        raise SystemExit(result.returncode)

comparisons = []
stage_counts = {}

for stage, expected_cases in (
    ("smoke", 3),
    ("pilot-v1", 18),
    ("sweep-v1", 268),
):
    original = evidence / stage
    reproduced = runs / stage

    names = {"fct.txt", "pfc.txt", "qlen.txt"}

    original_files = {
        p.relative_to(original).as_posix()
        for p in original.rglob("*")
        if p.is_file() and p.name in names
    }

    reproduced_files = {
        p.relative_to(reproduced).as_posix()
        for p in reproduced.rglob("*")
        if p.is_file() and p.name in names
    }

    assert len(original_files) == expected_cases * 3

    for relative in sorted(original_files | reproduced_files):
        a = original / relative
        b = reproduced / relative

        old = sha(a) if a.is_file() else ""
        new = sha(b) if b.is_file() else ""

        comparisons.append({
            "stage": stage,
            "file": relative,
            "original_sha256": old,
            "reproduced_sha256": new,
            "identical": bool(old and new and old == new),
        })

    stage_counts[stage] = {
        "expected_cases": expected_cases,
        "original_raw_files": len(original_files),
        "reproduced_raw_files": len(reproduced_files),
    }

input_count = 0
input_differences = []

for stage in ("pilot-v1", "sweep-v1"):
    for folder in ("topologies", "traffic"):
        a = evidence / stage / folder
        b = runs / stage / folder

        left = {p.relative_to(a) for p in a.rglob("*") if p.is_file()}
        right = {p.relative_to(b) for p in b.rglob("*") if p.is_file()}

        for relative in sorted(left | right):
            old = a / relative
            new = b / relative

            input_count += 1

            if not old.is_file() or not new.is_file() or sha(old) != sha(new):
                input_differences.append(f"{stage}/{folder}/{relative}")

with (work / "validation/raw-replay.csv").open("x", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(comparisons[0]))
    writer.writeheader()
    writer.writerows(comparisons)

identical = sum(r["identical"] for r in comparisons)

passed = (
    len(comparisons) == 867
    and identical == 867
    and not input_differences
)

report = {
    "clean_workspace_build": "PASSED",
    "stage_counts": stage_counts,
    "raw_measurement_files_compared": len(comparisons),
    "identical_raw_measurement_files": identical,
    "raw_measurement_differences": len(comparisons) - identical,
    "generated_input_files_compared": input_count,
    "generated_input_differences": input_differences,
    "status": "PASSED" if passed else "FAILED",
}

(work / "validation/reproduction-summary.json").write_text(
    json.dumps(report, indent=2) + "\n"
)

print(json.dumps(report, indent=2))

if not passed:
    raise SystemExit(2)
