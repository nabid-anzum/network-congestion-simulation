#!/usr/bin/env python3

import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def table(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))

def records(path):
    return [
        line.split()
        for line in path.read_text().splitlines()
        if line.strip()
    ]

def pfc_counts(path):
    rows = records(path)
    assert all(len(r) == 5 for r in rows)
    assert all(r[4] in ("0", "1") for r in rows)

    return (
        sum(r[4] == "1" for r in rows),
        sum(r[4] == "0" for r in rows)
    )

def p95(values):
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]

def verify_checksums():
    listed = set()

    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, relative = line.split("  ", 1)
        path = ROOT / relative

        assert path.resolve().is_relative_to(ROOT)
        assert not path.is_symlink()
        assert relative not in listed
        assert sha(path) == digest, relative

        listed.add(relative)

    actual = {
        p.relative_to(ROOT).as_posix()
        for p in ROOT.rglob("*")
        if p.is_file() and p.name != "SHA256SUMS"
    }

    assert actual == listed

    return len(listed)

def verify_smoke():
    summary = table(
        ROOT / "provenance/step003R2-smoke-summary.csv"
    )

    assert len(summary) == 3

    for row in summary:
        case = ROOT / "smoke" / row["algorithm"]
        fct = records(case / "fct.txt")

        assert len(fct) == 2
        assert all(len(r) == 8 for r in fct)
        assert all(int(r[4]) == 32768 for r in fct)
        assert all(int(r[6]) > 0 for r in fct)

        mean = statistics.mean(int(r[6]) for r in fct)

        assert mean == float(row["mean_fct_ns"])
        assert "time:" in (case / "qlen.txt").read_text()

        pauses, resumes = pfc_counts(case / "pfc.txt")

        assert pauses == int(row["pfc_pause_frames"])
        assert resumes == int(row["pfc_resume_frames"])

    return 6

def verify_matrix(name, expected_cases, expected_flows):
    base = ROOT / name
    summary = table(base / "summary.csv")

    assert len(summary) == expected_cases
    assert len(list((base / "cases").rglob("metrics.json"))) == expected_cases

    visited = set()
    completed = 0

    for row in summary:
        model = row["topology"]
        pattern = row["traffic"]
        algorithm = row["algorithm"]

        case = base / "cases" / model / pattern
        traffic = base / "traffic" / model / pattern

        if name == "sweep-v1":
            case = case / row["trial_seed"] / row["load"]
            case = case / algorithm / row["profile"]
            traffic = traffic / row["trial_seed"] / row["load"]
        else:
            case = case / algorithm

        assert case not in visited
        visited.add(case)

        topology = base / "topologies" / model / "topology.txt"

        assert sha(topology) == row["topology_sha256"]
        assert sha(traffic / "flow.txt") == row["traffic_sha256"]

        fct = records(case / "fct.txt")

        assert all(len(r) == 8 for r in fct)
        assert all(int(r[6]) > 0 for r in fct)

        assert len(fct) == int(row["completed_flows"])
        assert len(fct) == int(row["offered_flows"])
        assert int(row["unfinished_flows"]) == 0
        assert int(row["completed_after_queue_window"]) == 0

        all_times = [int(r[6]) / 1000 for r in fct]

        short_times = [
            int(r[6]) / 1000
            for r in fct if int(r[4]) <= 65536
        ]

        assert math.isclose(
            p95(all_times), float(row["fct_p95_us"])
        )

        assert math.isclose(
            p95(short_times), float(row["short_fct_p95_us"])
        )

        pauses, resumes = pfc_counts(case / "pfc.txt")

        assert pauses == int(row["pfc_pause_frames"])
        assert resumes == int(row["pfc_resume_frames"])

        assert "time:" in (case / "qlen.txt").read_text()
        assert (case / "simulation.log").is_file()
        assert (case / "config.txt").is_file()

        metrics = json.loads((case / "metrics.json").read_text())

        if name == "sweep-v1":
            for filename in (
                "config.txt",
                "fct.txt",
                "pfc.txt",
                "qlen.txt",
                "completed_flows.json",
            ):
                key = filename.replace(".", "_") + "_sha256"
                assert sha(case / filename) == metrics[key]

        completed += len(fct)

    assert completed == expected_flows

    return completed

def verify_replays():
    count = 0

    for model in ("nsu_proxy", "multi_plane"):
        for pattern in ("all_reduce", "many_to_one", "background"):
            for algorithm in ("dcqcn", "timely", "hpcc"):

                a = ROOT / "pilot-v1/cases" / model / pattern / algorithm

                b = ROOT / "sweep-v1/cases" / model / pattern
                b = b / "20261210/nominal" / algorithm / "baseline"

                for filename in ("fct.txt", "pfc.txt", "qlen.txt"):
                    assert sha(a / filename) == sha(b / filename)

                count += 1

    return count

checked = verify_checksums()
smoke = verify_smoke()
pilot = verify_matrix("pilot-v1", 18, 5514)
sweep = verify_matrix("sweep-v1", 268, 83016)
replays = verify_replays()

assert replays == 18
assert smoke + pilot + sweep == 88536

print(json.dumps({
    "evidence_files_verified": checked,
    "smoke_cases": 3,
    "pilot_cases": 18,
    "sweep_cases": 268,
    "total_simulation_executions": 289,
    "total_completed_flow_records": smoke + pilot + sweep,
    "exact_pilot_replays": replays,
    "fct_p95_recalculation": "PASSED",
    "short_flow_p95_recalculation": "PASSED",
    "pfc_count_recalculation": "PASSED",
    "raw_output_checksum_verification": "PASSED",
    "full_queue_statistical_audit": "PENDING",
    "status": "PASSED"
}, indent=2))
