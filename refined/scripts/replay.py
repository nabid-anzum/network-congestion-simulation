#!/usr/bin/env python3

import csv
import hashlib
import json
import os
import subprocess
import sys
import time

from collections import Counter
from pathlib import Path

pkg = Path(__file__).resolve().parent.parent

sim, tc, out = map(
    lambda value: Path(value).resolve(),
    sys.argv[1:]
)

assert os.geteuid() != 0

for path in (pkg, sim, tc, out):
    assert not any(c.isspace() for c in str(path)), path

assert not out.is_relative_to(pkg / "evidence")

mm = tc / "bin/micromamba"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save_json(path, value):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(path)

def package_file(value):
    path = (pkg / value).resolve()

    assert path.is_relative_to(pkg), path
    assert path.is_file(), path

    return path

catalog = json.loads(
    (pkg / "catalog.json").read_text()
)

assert len(catalog["cases"]) == 279

engine = sha(sim / "build/scratch/third")

out.mkdir(parents=True, exist_ok=True)

results = []
fresh = reused = 0

for index, entry in enumerate(catalog["cases"], 1):
    case = (out / "cases" / entry["id"]).resolve()

    assert case.is_relative_to(out / "cases")

    receipt_path = case / "replay-receipt.json"

    expected = {
        name: item["sha256"]
        for name, item in entry["raw"].items()
    }

    assert set(expected) == (
        {"fct.txt", "qlen.txt", "pfc.txt"}
        | ({"collective-events.csv"} if entry["plan"] else set())
    )

    for name, item in entry["raw"].items():
        assert sha(
            package_file(item["path"])
        ) == item["sha256"]

    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())

        assert receipt["case"] == entry["id"]
        assert receipt["engine_sha256"] == engine
        assert receipt["raw"] == expected

        for name, digest in expected.items():
            assert sha(case / name) == digest

        reused += 1

        print(
            f"[{index:03d}/279] Verified existing case:",
            entry["id"], flush=True
        )

    else:
        if case.exists():
            preserved = case.with_name(
                case.name + "-incomplete-" + str(time.time_ns())
            )

            case.rename(preserved)

        case.mkdir(parents=True)

        replacements = {
            "TOPOLOGY_FILE": str(
                package_file(entry["topology"])
            ),
            "FLOW_FILE": str(
                package_file(entry["flow"])
            ),
            "TRACE_FILE": str(
                package_file(entry["trace"])
            ),
            "TRACE_OUTPUT_FILE": str(case / "trace.bin"),
            "FCT_OUTPUT_FILE": str(case / "fct.txt"),
            "PFC_OUTPUT_FILE": str(case / "pfc.txt"),
            "QLEN_MON_FILE": str(case / "qlen.txt")
        }

        lines = []
        seen = Counter()

        original = package_file(entry["config"])

        for line in original.read_text().splitlines():
            fields = line.split(maxsplit=1)

            if fields and fields[0] in replacements:
                key = fields[0]
                lines.append(key + " " + replacements[key])
                seen[key] += 1
            else:
                lines.append(line)

        assert all(seen[k] == 1 for k in replacements)

        config = case / "config.txt"

        config.write_text("\n".join(lines) + "\n")

        args = f"scratch/third {config}"

        if entry["plan"]:
            args += (
                f" {package_file(entry['plan'])}"
                f" {case / 'collective-events.csv'}"
            )

        command = [
            "/usr/bin/timeout",
            "--kill-after=15s",
            "5m",
            str(mm),
            "--no-rc",
            "run",
            "--prefix",
            str(tc / "legacy"),
            "python",
            "waf",
            "-j2",
            "--run",
            args
        ]

        print(
            f"[{index:03d}/279] {entry['id']}",
            flush=True
        )

        with (case / "simulation.log").open("x") as log:
            run = subprocess.run(
                command,
                cwd=sim,
                stdout=log,
                stderr=subprocess.STDOUT
            )

        if run.returncode:
            print(
                (case / "simulation.log").read_text()[-6000:],
                flush=True
            )

            raise RuntimeError(
                f"Replay failed: {entry['id']}"
            )

        actual = {
            name: sha(case / name)
            for name in expected
        }

        assert actual == expected, {
            "case": entry["id"],
            "different": [
                name for name in expected
                if actual[name] != expected[name]
            ]
        }

        save_json(receipt_path, {
            "case": entry["id"],
            "engine_sha256": engine,
            "raw": actual,
            "status": "PASSED"
        })

        fresh += 1

    for name, digest in expected.items():
        results.append({
            "case": entry["id"],
            "file": name,
            "reference_sha256": digest,
            "replay_sha256": sha(case / name),
            "identical": True
        })

    print("  Exact matches:", len(expected), flush=True)

assert fresh + reused == 279
assert len(results) == 927

assert sum(
    row["file"] == "collective-events.csv"
    for row in results
) == 90

with (out / "raw-replay.csv").open("w", newline="") as f:
    writer = csv.DictWriter(
        f, fieldnames=list(results[0])
    )
    writer.writeheader()
    writer.writerows(results)

summary = {
    "replayed_cases": 279,
    "fresh_executions": fresh,
    "verified_cases_reused": reused,
    "fct_queue_pfc_files_identical": 837,
    "collective_event_logs_identical": 90,
    "total_exact_file_matches": 927,
    "different_raw_files": 0,
    "clean_engine_sha256": engine,
    "status": "PASSED"
}

save_json(out / "verification.json", summary)

print(json.dumps(summary, indent=2))
print("FULL SUPPLEMENTAL REPRODUCTION PASSED")
