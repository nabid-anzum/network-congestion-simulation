#!/usr/bin/env python3

import csv
import json
import os
import shutil
import statistics
import sys
import tempfile
import time

from collections import defaultdict
from pathlib import Path

import pilot as p


SEEDS = (20261210, 20261220, 20261230)
TRAIN = SEEDS[:2]
HOLDOUT = SEEDS[2]

LOADS = {
    "nominal": 1.0,
    "high_bulk": 1.5,
}

PROFILES = {
    "baseline": (1.0, 1.0),
    "ecn_half": (0.5, 1.0),
    "ecn_double": (2.0, 1.0),
    "ai_half": (1.0, 0.5),
    "ai_double": (1.0, 2.0),
}

OUT = Path(os.environ["RUNS"]) / "sweep-v1"

RAW_FILES = (
    "config.txt",
    "fct.txt",
    "pfc.txt",
    "qlen.txt",
    "completed_flows.json",
)

records = {}
inputs = {}


def atomic_json(path, obj):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(obj, indent=2) + "\n")
    temp.replace(path)


def write_csv(path, rows):
    rows = list(rows)

    if not rows:
        raise RuntimeError(f"No rows for {path}")

    temp = path.with_suffix(path.suffix + ".tmp")

    with temp.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

    temp.replace(path)


def resource_check():
    memory = next(
        int(line.split()[1])
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )

    if memory < 8 * 1024 * 1024:
        raise RuntimeError("Available RAM below 8 GiB")

    if shutil.disk_usage(OUT).free < 10 * 1024**3:
        raise RuntimeError("Available disk below 10 GiB")


def ensure_directory(generated, target):
    if target.exists():
        if not target.is_dir() or target.is_symlink():
            raise RuntimeError(f"Unsafe existing path: {target}")

        actual = {x.name for x in target.iterdir()}
        wanted = {x.name for x in generated.iterdir()}

        assert actual == wanted

        for item in generated.iterdir():
            assert p.sha(item) == p.sha(target / item.name)

    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        generated.rename(target)


def prepare_inputs(model_name, pattern, trial, load):
    key = (model_name, pattern, trial, load)

    if key in inputs:
        return inputs[key]

    model = p.MODELS[model_name]

    model_index = list(p.MODELS).index(model_name)
    pattern_index = p.PATTERNS.index(pattern)

    seed = trial + 100 * model_index + pattern_index

    topology_dir = OUT / "topologies" / model_name

    traffic_dir = (
        OUT / "traffic" / model_name /
        pattern / str(trial) / load
    )

    expected = p.make_flows(
        model["hosts"],
        pattern,
        seed
    )

    for row in expected:
        if row["size"] > p.SHORT_MAX:
            row["size"] = int(
                row["size"] * LOADS[load]
            )

    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        temp = Path(temp)

        _, _, ports = p.generate_topology(
            temp / "topology",
            model
        )

        p.write_flows(
            temp / "traffic",
            expected
        )

        ensure_directory(
            temp / "topology",
            topology_dir
        )

        ensure_directory(
            temp / "traffic",
            traffic_dir
        )

    result = (
        topology_dir / "topology.txt",
        topology_dir / "trace.txt",
        traffic_dir / "flow.txt",
        ports,
        expected,
        seed,
    )

    inputs[key] = result
    return result


def configure_profile(path, algorithm, profile):
    ecn_factor, rate_factor = PROFILES[profile]

    ai = int(
        p.ALGORITHMS[algorithm]["RATE_AI"]
        .replace("Mb/s", "")
    )

    hai = int(
        p.ALGORITHMS[algorithm]["RATE_HAI"]
        .replace("Mb/s", "")
    )

    ai = int(ai * rate_factor)

    if algorithm != "hpcc":
        hai = int(hai * rate_factor)

    kmin = int(400 * ecn_factor)
    kmax = int(1600 * ecn_factor)

    changes = {
        "KMIN_MAP": f"1 100000000000 {kmin}",
        "KMAX_MAP": f"1 100000000000 {kmax}",
        "RATE_AI": f"{ai}Mb/s",
        "RATE_HAI": f"{hai}Mb/s",
    }

    lines = []
    seen = set()

    for line in path.read_text().splitlines():
        parts = line.split()

        if parts and parts[0] in changes:
            key = parts[0]
            line = f"{key} {changes[key]}"
            seen.add(key)

        lines.append(line)

    assert seen == set(changes)

    path.write_text("\n".join(lines) + "\n")

    return {
        "ecn_kmin": kmin,
        "ecn_kmax": kmax,
        "rate_ai_mbps": ai,
        "rate_hai_mbps": hai,
    }


def save_record(key, result):
    records[key] = result

    write_csv(
        OUT / "summary.csv",
        records.values()
    )


def execute(model, pattern, algorithm, trial, load, profile):
    key = (
        model,
        pattern,
        algorithm,
        trial,
        load,
        profile,
    )

    if key in records:
        return records[key]

    resource_check()

    topology, trace, flow, ports, expected, seed = (
        prepare_inputs(model, pattern, trial, load)
    )

    case = (
        OUT / "cases" / model / pattern /
        str(trial) / load / algorithm / profile
    )

    identity = {
        "topology": model,
        "traffic": pattern,
        "algorithm": algorithm,
        "trial_seed": trial,
        "workload_seed": seed,
        "load": load,
        "profile": profile,
        "topology_sha256": p.sha(topology),
        "traffic_sha256": p.sha(flow),
    }

    meta_path = case / "metrics.json"

    if meta_path.is_file():
        result = json.loads(meta_path.read_text())

        for name, value in identity.items():
            assert result[name] == value

        for filename in RAW_FILES:
            assert p.sha(case / filename) == result[
                filename.replace(".", "_") + "_sha256"
            ]

        save_record(key, result)

        print("REUSED VERIFIED CASE:", key, flush=True)

        return result

    if case.exists():
        failed = OUT / "failed-attempts"
        failed.mkdir(exist_ok=True)

        case.rename(
            failed / ("-".join(map(str, key)) +
                      "-" + str(time.time_ns()))
        )

    case.mkdir(parents=True)

    config = p.create_config(
        case,
        topology,
        flow,
        trace,
        algorithm
    )

    settings = configure_profile(
        config,
        algorithm,
        profile
    )

    print(
        f"[{len(records) + 1}] "
        f"{model}/{pattern}/{algorithm} "
        f"seed={trial} load={load} profile={profile}",
        flush=True
    )

    elapsed = p.run_case(case, config)

    metrics = p.parse_results(
        case,
        expected,
        ports
    )

    result = {
        **identity,
        **settings,
        **metrics,
        "runtime_seconds": round(elapsed, 3),
    }

    for filename in RAW_FILES:
        result[
            filename.replace(".", "_") + "_sha256"
        ] = p.sha(case / filename)

    atomic_json(meta_path, result)

    save_record(key, result)

    print(
        f'  flows={result["completed_flows"]}/'
        f'{result["offered_flows"]} '
        f'short_p95_us={result["short_fct_p95_us"]} '
        f'all_p95_us={result["fct_p95_us"]} '
        f'queue_max_kB={result["queue_max_bin_kb"]} '
        f'PFC={result["pfc_pause_frames"]} '
        f'wall_s={elapsed:.2f}',
        flush=True
    )

    return result


def aggregate(rows):
    valid = all(
        r["unfinished_flows"] == 0
        and r["completed_after_queue_window"] == 0
        and r["short_fct_p95_us"] is not None
        for r in rows
    )

    def avg(field):
        values = [
            r[field] for r in rows
            if r[field] is not None
        ]

        return statistics.mean(values) if values else None

    return {
        "valid_completion": valid,
        "mean_short_p95_us": avg("short_fct_p95_us"),
        "mean_all_p95_us": avg("fct_p95_us"),
        "mean_queue_max_kb": avg("queue_max_bin_kb"),
        "total_pfc_pauses": sum(
            r["pfc_pause_frames"] for r in rows
        ),
    }


def select_profiles():
    scores = []
    selections = []

    for model in p.MODELS:
        for pattern in p.PATTERNS:
            for algorithm in p.ALGORITHMS:

                summary = {}

                for profile in PROFILES:
                    rows = [
                        records[(
                            model, pattern, algorithm,
                            seed, "nominal", profile
                        )]
                        for seed in TRAIN
                    ]

                    summary[profile] = aggregate(rows)

                baseline = summary["baseline"]

                candidates = []

                for profile, score in summary.items():

                    eligible = score["valid_completion"]

                    if baseline["valid_completion"] and eligible:
                        eligible = (
                            score["mean_all_p95_us"]
                            <= 1.10 * baseline["mean_all_p95_us"]
                            and score["mean_queue_max_kb"]
                            <= 1.10 * baseline["mean_queue_max_kb"]
                            and score["total_pfc_pauses"]
                            <= baseline["total_pfc_pauses"]
                        )

                    scores.append({
                        "topology": model,
                        "traffic": pattern,
                        "algorithm": algorithm,
                        "profile": profile,
                        **score,
                        "eligible": eligible,
                    })

                    if eligible:
                        candidates.append(profile)

                if candidates:
                    selected = min(
                        candidates,
                        key=lambda name: (
                            summary[name]["mean_short_p95_us"],
                            summary[name]["mean_all_p95_us"],
                            summary[name]["mean_queue_max_kb"],
                            summary[name]["total_pfc_pauses"],
                            name != "baseline",
                            name,
                        )
                    )

                    status = "eligible_candidate"

                else:
                    selected = "baseline"
                    status = "no_valid_candidate"

                selections.append({
                    "topology": model,
                    "traffic": pattern,
                    "algorithm": algorithm,
                    "selected_profile": selected,
                    "selection_status": status,
                    "baseline_short_p95_us":
                        baseline["mean_short_p95_us"],
                    "selected_short_p95_us":
                        summary[selected]["mean_short_p95_us"],
                })

    assert len(scores) == 90
    assert len(selections) == 18

    write_csv(OUT / "training-scores.csv", scores)
    write_csv(OUT / "selections.csv", selections)

    return selections


def heldout_comparison(selections):
    comparisons = []

    fields = (
        "completion_ratio",
        "unfinished_flows",
        "completed_after_queue_window",
        "short_fct_p95_us",
        "fct_p95_us",
        "queue_mean_bin_kb",
        "queue_p95_bin_kb",
        "queue_max_bin_kb",
        "pfc_pause_frames",
    )

    for item in selections:
        model = item["topology"]
        pattern = item["traffic"]
        algorithm = item["algorithm"]
        profile = item["selected_profile"]

        for load in LOADS:
            baseline = execute(
                model, pattern, algorithm,
                HOLDOUT, load, "baseline"
            )

            chosen = execute(
                model, pattern, algorithm,
                HOLDOUT, load, profile
            )

            assert baseline["traffic_sha256"] == (
                chosen["traffic_sha256"]
            )

            assert baseline["topology_sha256"] == (
                chosen["topology_sha256"]
            )

            result = {
                "topology": model,
                "traffic": pattern,
                "algorithm": algorithm,
                "load": load,
                "heldout_seed": HOLDOUT,
                "selected_profile": profile,
                "selection_status": item["selection_status"],
            }

            for name in fields:
                result["baseline_" + name] = baseline[name]
                result["selected_" + name] = chosen[name]

            comparisons.append(result)

    assert len(comparisons) == 36

    write_csv(
        OUT / "heldout-comparison.csv",
        comparisons
    )


def validate_replay():
    replay = []

    original = (
        Path(os.environ["RUNS"]) / "pilot-v1"
    )

    for model in p.MODELS:
        for pattern in p.PATTERNS:
            for algorithm in p.ALGORITHMS:
                previous = (
                    original / "cases" /
                    model / pattern / algorithm
                )

                current = (
                    OUT / "cases" / model /
                    pattern / str(TRAIN[0]) /
                    "nominal" / algorithm / "baseline"
                )

                same_topology = (
                    p.sha(original / "topologies" /
                          model / "topology.txt")
                    ==
                    p.sha(OUT / "topologies" /
                          model / "topology.txt")
                )

                same_traffic = (
                    p.sha(original / "traffic" /
                          model / pattern / "flow.txt")
                    ==
                    p.sha(OUT / "traffic" / model /
                          pattern / str(TRAIN[0]) /
                          "nominal" / "flow.txt")
                )

                assert same_topology
                assert same_traffic

                replay.append({
                    "topology": model,
                    "traffic": pattern,
                    "algorithm": algorithm,
                    "identical_topology": same_topology,
                    "identical_traffic": same_traffic,
                    "identical_fct":
                        p.sha(previous / "fct.txt")
                        == p.sha(current / "fct.txt"),
                    "identical_queue":
                        p.sha(previous / "qlen.txt")
                        == p.sha(current / "qlen.txt"),
                    "identical_pfc":
                        p.sha(previous / "pfc.txt")
                        == p.sha(current / "pfc.txt"),
                })

    write_csv(OUT / "pilot-replay.csv", replay)

    exact = sum(
        r["identical_fct"]
        and r["identical_queue"]
        and r["identical_pfc"]
        for r in replay
    )

    print(
        f"Exact pilot raw-output replays: {exact}/18",
        flush=True
    )

    if exact != 18:
        print(
            "WARNING: Replay differences require analysis.",
            flush=True
        )


def validate_matrix(selections):
    baseline = [
        r for r in records.values()
        if r["profile"] == "baseline"
    ]

    assert len(baseline) == 108

    training_tuned = [
        r for r in records.values()
        if r["trial_seed"] in TRAIN
        and r["profile"] != "baseline"
    ]

    assert len(training_tuned) == 144

    expected_extra = 2 * sum(
        r["selected_profile"] != "baseline"
        for r in selections
    )

    assert len(records) == 252 + expected_extra

    groups = defaultdict(list)

    for row in records.values():
        key = (
            row["topology"],
            row["traffic"],
            row["trial_seed"],
            row["load"],
        )
        groups[key].append(row)

    assert len(groups) == 36

    for key, group in groups.items():
        assert len({
            r["topology_sha256"] for r in group
        }) == 1

        assert len({
            r["traffic_sha256"] for r in group
        }) == 1

        assert len({
            r["offered_flows"] for r in group
        }) == 1

        assert len({
            r["offered_bytes"] for r in group
        }) == 1

        assert {
            r["algorithm"] for r in group
            if r["profile"] == "baseline"
        } == set(p.ALGORITHMS)

    write_csv(
        OUT / "baseline-summary.csv",
        baseline
    )

    offered = sum(
        r["offered_flows"]
        for r in records.values()
    )

    completed = sum(
        r["completed_flows"]
        for r in records.values()
    )

    incomplete_cases = sum(
        r["unfinished_flows"] > 0
        for r in records.values()
    )

    late_cases = sum(
        r["completed_after_queue_window"] > 0
        for r in records.values()
    )

    status = {
        "total_cases": len(records),
        "baseline_cases": len(baseline),
        "training_tuning_cases": len(training_tuned),
        "extra_heldout_cases": expected_extra,
        "paired_input_groups": len(groups),
        "offered_flows": offered,
        "completed_flows": completed,
        "unfinished_flows": offered - completed,
        "cases_with_unfinished_flows": incomplete_cases,
        "cases_with_late_completions": late_cases,
        "matrix_validation": "PASSED",
        "scientific_acceptance": "PENDING_REVIEW",
    }

    atomic_json(OUT / "status.json", status)

    print()
    print(json.dumps(status, indent=2), flush=True)


def main():
    OUT.mkdir(exist_ok=True)

    manifest = {
        "trial_seeds": list(SEEDS),
        "training_seeds": list(TRAIN),
        "heldout_seed": HOLDOUT,
        "bulk_size_multipliers": LOADS,
        "profiles": {
            key: list(value)
            for key, value in PROFILES.items()
        },
        "models": p.MODELS,
        "baseline_algorithm_settings": p.ALGORITHMS,
        "short_flow_max_bytes": p.SHORT_MAX,
        "queue_monitor_start_ns": p.MON_START,
        "queue_monitor_end_ns": p.MON_END,
        "simulation_stop_ns": p.STOP_NS,
        "pilot_script_sha256":
            p.sha(Path(p.__file__)),
        "sweep_script_sha256":
            p.sha(Path(__file__)),
        "simulator_binary_sha256":
            p.sha(p.SIM / "build" / "scratch" / "third"),
    }

    manifest_path = OUT / "manifest.json"

    if manifest_path.exists():
        assert json.loads(
            manifest_path.read_text()
        ) == manifest
    else:
        atomic_json(manifest_path, manifest)

    print(
        "PHASE A: DEVELOPMENT WORKLOADS",
        flush=True
    )

    for trial in TRAIN:
        for model in p.MODELS:
            for pattern in p.PATTERNS:
                for algorithm in p.ALGORITHMS:

                    for profile in PROFILES:
                        execute(
                            model, pattern, algorithm,
                            trial, "nominal", profile
                        )

                    execute(
                        model, pattern, algorithm,
                        trial, "high_bulk", "baseline"
                    )

    assert len(records) == 216

    print(
        "PHASE B: SELECTING CANDIDATE SETTINGS",
        flush=True
    )

    selections = select_profiles()

    for item in selections:
        print(item, flush=True)

    print(
        "PHASE C: HELD-OUT VALIDATION",
        flush=True
    )

    heldout_comparison(selections)

    print(
        "PHASE D: REPLAY AND MATRIX VERIFICATION",
        flush=True
    )

    validate_replay()
    validate_matrix(selections)

    print(
        "EXPERIMENT SWEEPS COMPLETE",
        flush=True
    )


if __name__ == "__main__":
    main()
