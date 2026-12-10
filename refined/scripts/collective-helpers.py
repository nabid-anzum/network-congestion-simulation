import csv
import hashlib
import json
import math
import os
import random
import subprocess
import sys

from collections import Counter, defaultdict
from pathlib import Path

repo, dual, sim, tc, out = map(Path, sys.argv[1:])

assert os.geteuid() != 0

ALGORITHMS = ("dcqcn", "timely", "hpcc")
SEED = 20261230
FIRST_NS = 1997100000
GAP_NS = 60000
SHORT_MAX = 65536

mm = tc / "bin/micromamba"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def save_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")

def save_csv(path, rows):
    assert rows
    with path.open("x", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(rows[0])
        )
        writer.writeheader()
        writer.writerows(rows)

def require(condition, message):
    if not condition:
        raise AssertionError(message)

def p95(values):
    assert values
    return sorted(values)[math.ceil(.95 * len(values)) - 1]

def seconds(ns):
    return f"{ns // 1000000000}.{ns % 1000000000:09d}"

def decode_ip(value):
    return (int(value, 16) >> 8) & 65535

def read_config(path):
    values = {}

    for line in path.read_text().splitlines():
        fields = line.split(maxsplit=1)

        if len(fields) == 2:
            values[fields[0]] = fields[1]

    return values

def make_config(template, case, inputs=None):
    replacements = {
        "TRACE_OUTPUT_FILE": str(case / "trace.bin"),
        "FCT_OUTPUT_FILE": str(case / "fct.txt"),
        "PFC_OUTPUT_FILE": str(case / "pfc.txt"),
        "QLEN_MON_FILE": str(case / "qlen.txt"),
        "ENABLE_TRACE": "0"
    }

    if inputs:
        replacements.update(inputs)

    lines = []
    seen = Counter()

    for line in template.read_text().splitlines():
        fields = line.split(maxsplit=1)

        if fields and fields[0] in replacements:
            key = fields[0]
            lines.append(key + " " + replacements[key])
            seen[key] += 1
        else:
            lines.append(line)

    assert all(seen[k] == 1 for k in replacements), seen

    path = case / "config.txt"
    path.write_text("\n".join(lines) + "\n")

    return path

def run_case(case, config, plan=None):
    arguments = f"scratch/third {config}"

    if plan:
        arguments += f" {plan} {case / 'collective-events.csv'}"

    command = [
        "/usr/bin/timeout",
        "--kill-after=15s", "5m",
        str(mm), "--no-rc", "run",
        "--prefix", str(tc / "legacy"),
        "python", "waf", "-j2",
        "--run", arguments
    ]

    with (case / "simulation.log").open("x") as log:
        result = subprocess.run(
            command, cwd=sim,
            stdout=log,
            stderr=subprocess.STDOUT
        )

    if result.returncode:
        print(
            (case / "simulation.log").read_text()[-6000:],
            flush=True
        )
        raise RuntimeError(
            f"Simulation failed: {case}; "
            f"exit={result.returncode}"
        )

def topology_ports(path):
    rows = [
        line.split()
        for line in path.read_text().splitlines()
        if line.strip()
    ]

    nodes, switches, links = map(int, rows[0])
    switch_ids = set(map(int, rows[1]))

    assert len(switch_ids) == switches
    assert len(rows[2:]) == links

    degree = Counter()

    for row in rows[2:]:
        a, b = map(int, row[:2])

        assert 0 <= a < nodes
        assert 0 <= b < nodes

        degree[a] += 1
        degree[b] += 1

    return {
        (node, port)
        for node in switch_ids
        for port in range(1, degree[node] + 1)
    }, nodes, switch_ids

def queue_stats(path, config, topology):
    values = read_config(config)

    end = int(values["QLEN_MON_END"])
    start = int(values["QLEN_MON_START"])

    expected, _, _ = topology_ports(topology)
    per_port = (end - start) // 100 + 1

    snapshot = {}
    current = None

    for line in path.read_text().splitlines():
        fields = line.split()

        if not fields:
            continue

        if fields[0] == "time:":
            current = int(fields[1])
            continue

        if current == end:
            node, port = map(int, fields[:2])
            bins = list(map(int, fields[2:]))

            assert bins
            assert all(v >= 0 for v in bins)
            assert sum(bins) == per_port
            assert (node, port) not in snapshot

            snapshot[node, port] = bins

    assert set(snapshot) == expected

    hist = Counter()

    for bins in snapshot.values():
        for index, count in enumerate(bins):
            if count:
                hist[index] += count

    samples = sum(hist.values())
    target = math.ceil(samples * .95)
    cumulative = 0

    for index, count in sorted(hist.items()):
        cumulative += count
        if cumulative >= target:
            queue_p95 = index
            break

    return {
        "queue_samples": samples,
        "queue_mean_bin_kb": (
            sum(k * v for k, v in hist.items()) / samples
        ),
        "queue_p95_bin_kb": queue_p95,
        "queue_peak_bin_kb": max(hist)
    }

# First verify that the modified executable preserves
# the original non-collective simulation behavior.

regression = []

for algorithm in ALGORITHMS:
    old = (
        dual / "results/cases/balanced_rails" / algorithm
    )

    case = out / "regression" / algorithm
    case.mkdir(parents=True)

    config = make_config(old / "config.txt", case)

    print(
        "Regression:", algorithm.upper(),
        flush=True
    )

    run_case(case, config)

    for filename in ("fct.txt", "qlen.txt", "pfc.txt"):
        a = sha(old / filename)
        b = sha(case / filename)

        regression.append({
            "algorithm": algorithm,
            "file": filename,
            "reference_sha256": a,
            "new_engine_sha256": b,
            "identical": a == b
        })

save_csv(out / "regression.csv", regression)

assert len(regression) == 9
assert all(r["identical"] for r in regression), regression

print(
    "Original-mode regression: 9/9 raw files identical",
    flush=True
)

def generate_workload(model, hosts, rails, directory):
    directory.mkdir(parents=True)

    rng = random.Random(SEED)

    order = list(range(hosts))
    rng.shuffle(order)

    groups = [
        order[i:i+8] for i in range(0, hosts, 8)
    ]

    rows = []
    dport = 2000

    for group, ranks in enumerate(groups):
        assert len(ranks) == 8

        # High-bulk workload: short chunks stay 64 KiB;
        # bulk chunks use 1.5 times the nominal 256 KiB.
        size = 65536 if group % 2 == 0 else 393216

        for phase in range(14):
            for rank, src in enumerate(ranks):
                dst = ranks[(rank + 1) % 8]

                rail = (rank + phase) % rails

                rows.append({
                    "group": group,
                    "phase": phase,
                    "operation": (
                        "reduce_scatter" if phase < 7
                        else "all_gather"
                    ),
                    "rank": rank,
                    "logical_src": src,
                    "logical_dst": dst,
                    "rail": rail,
                    "src": rail * hosts + src,
                    "dst": rail * hosts + dst,
                    "pg": 3,
                    "dport": dport,
                    "size": size,
                    "first_release_ns": FIRST_NS,
                    "fixed_start_ns": FIRST_NS + phase * GAP_NS
                })

                dport += 1

    assert len(rows) == hosts * 14
    assert len({r["dport"] for r in rows}) == len(rows)

    for group, ranks in enumerate(groups):
        for phase in range(14):
            transfers = [
                r for r in rows
                if r["group"] == group
                and r["phase"] == phase
            ]

            assert len(transfers) == 8
            assert {r["logical_src"] for r in transfers} == set(ranks)
            assert {r["logical_dst"] for r in transfers} == set(ranks)

            if rails == 2:
                assert Counter(
                    r["rail"] for r in transfers
                ) == {0: 4, 1: 4}

    save_csv(directory / "logical-flows.csv", rows)

    fixed = directory / "fixed-flow.txt"
    empty = directory / "empty-flow.txt"
    plan = directory / "collective-plan.txt"

    empty.write_text("0\n")

    with fixed.open("x") as f:
        f.write(f"{len(rows)}\n")

        for r in sorted(
            rows, key=lambda r: (
                r["fixed_start_ns"], r["dport"]
            )
        ):
            f.write(
                f'{r["src"]} {r["dst"]} {r["pg"]} '
                f'{r["dport"]} {r["size"]} '
                f'{seconds(r["fixed_start_ns"])}\n'
            )

    with plan.open("x") as f:
        f.write(f"{len(rows)}\n")

        for r in rows:
            f.write(
                f'{r["group"]} {r["phase"]} '
                f'{r["src"]} {r["dst"]} {r["pg"]} '
                f'{r["dport"]} {r["size"]} '
                f'{r["first_release_ns"]}\n'
            )

    save_json(directory / "workload-metadata.json", {
        "model": model,
        "seed": SEED,
        "logical_hosts": hosts,
        "rails": rails,
        "groups": groups,
        "phases_per_group": 14,
        "transfers": len(rows),
        "offered_bytes": sum(r["size"] for r in rows),
        "fixed_phase_gap_ns": GAP_NS,
        "synchronized_phase_gap_ns": 1,
        "communication_only": True
    })

    return rows, fixed, empty, plan

def validate_case(
    case, config, topology,
    expected, model, algorithm, mode
):
    expected_by_port = {
        r["dport"]: r for r in expected
    }

    completed = {}

    end = int(read_config(config)["QLEN_MON_END"])

    for line in (case / "fct.txt").read_text().splitlines():
        fields = line.split()

        assert len(fields) == 8

        src, dst = map(decode_ip, fields[:2])

        sport, dport, size, start, duration, standalone = map(
            int, fields[2:]
        )

        assert dport in expected_by_port
        assert dport not in completed

        row = expected_by_port[dport]

        assert src == row["src"]
        assert dst == row["dst"]
        assert size == row["size"]
        assert duration > 0 and standalone > 0
        assert start + duration <= end

        if mode == "fixed":
            assert abs(start - row["fixed_start_ns"]) <= 2

        completed[dport] = {
            **row,
            "actual_start_ns": start,
            "fct_ns": duration,
            "finish_ns": start + duration,
            "standalone_ns": standalone
        }

    assert set(completed) == set(expected_by_port)

    phase_flows = defaultdict(list)

    for row in completed.values():
        phase_flows[row["group"], row["phase"]].append(row)

    groups = sorted({r["group"] for r in expected})

    phase_results = []
    collective_results = []

    events = defaultdict(list)

    if mode == "synchronized":
        with (case / "collective-events.csv").open() as f:
            for event in csv.DictReader(f):
                group = int(event["group"])
                phase = int(event["phase"])

                assert group in groups
                assert 0 <= phase < 14
                assert event["event"] in {
                    "release", "flow_done",
                    "phase_done", "collective_done"
                }

                events[group, phase].append(event)

        assert set(events) == set(phase_flows)

    overlaps = 0
    dependency_checks = 0

    for group in groups:
        previous_end = None
        first_start = None
        group_finish = 0

        for phase in range(14):
            transfers = phase_flows[group, phase]

            assert len(transfers) == 8

            start = min(r["actual_start_ns"] for r in transfers)
            finish = max(r["finish_ns"] for r in transfers)

            if first_start is None:
                first_start = start

            if previous_end is not None:
                overlaps += int(start < previous_end)

                if mode == "synchronized":
                    assert start == previous_end + 1
                    dependency_checks += 1

            if mode == "synchronized":
                phase_events = events[group, phase]

                releases = [
                    e for e in phase_events
                    if e["event"] == "release"
                ]

                done = [
                    e for e in phase_events
                    if e["event"] == "phase_done"
                ]

                flow_done = [
                    e for e in phase_events
                    if e["event"] == "flow_done"
                ]

                collective_done = [
                    e for e in phase_events
                    if e["event"] == "collective_done"
                ]

                assert len(releases) == 1
                assert len(done) == 1
                assert len(flow_done) == 8
                assert len(collective_done) == int(phase == 13)

                expected_event_order = (
                    ["release"] + ["flow_done"] * 8
                    + ["phase_done"]
                    + (["collective_done"] if phase == 13 else [])
                )

                assert [
                    e["event"] for e in phase_events
                ] == expected_event_order

                timestamps = [
                    int(e["time_ns"]) for e in phase_events
                ]

                assert timestamps == sorted(timestamps)

                assert int(releases[0]["time_ns"]) == start
                assert int(done[0]["time_ns"]) == finish

                actual_completions = {
                    int(e["dport"]): int(e["time_ns"])
                    for e in flow_done
                }

                assert actual_completions == {
                    r["dport"]: r["finish_ns"]
                    for r in transfers
                }

                assert all(
                    r["actual_start_ns"] == start
                    for r in transfers
                )

                if collective_done:
                    assert int(
                        collective_done[0]["time_ns"]
                    ) == finish

            phase_results.append({
                "group": group,
                "phase": phase,
                "transfers": len(transfers),
                "start_ns": start,
                "finish_ns": finish,
                "phase_duration_ns": finish - start,
                "previous_phase_finish_ns": (
                    "" if previous_end is None else previous_end
                ),
                "dependency_satisfied": (
                    previous_end is None
                    or start >= previous_end
                )
            })

            previous_end = finish
            group_finish = max(group_finish, finish)

        collective_results.append({
            "group": group,
            "first_start_ns": first_start,
            "last_finish_ns": group_finish,
            "completion_us": (
                (group_finish - first_start) / 1000
            )
        })

    if mode == "synchronized":
        assert overlaps == 0
        assert dependency_checks == len(groups) * 13

    _, nodes, switch_ids = topology_ports(topology)

    pause = 0
    resume = 0

    for line in (case / "pfc.txt").read_text().splitlines():
        timestamp, node, node_type, port, event = map(
            int, line.split()
        )

        assert 0 <= node < nodes
        assert node_type == int(node in switch_ids)
        assert event in (0, 1)

        pause += int(event == 1)
        resume += int(event == 0)

    fcts = [r["fct_ns"] for r in completed.values()]

    shorts = [
        r["fct_ns"] for r in completed.values()
        if r["size"] <= SHORT_MAX
    ]

    collective_times = [
        r["completion_us"] for r in collective_results
    ]

    result = {
        "model": model,
        "algorithm": algorithm,
        "mode": mode,
        "seed": SEED,
        "offered_flows": len(expected),
        "completed_flows": len(completed),
        "groups": len(groups),
        "completed_phases": len(phase_results),
        "dependency_checks": dependency_checks,
        "phase_overlaps": overlaps,
        "offered_bytes": sum(r["size"] for r in expected),
        "short_fct_p95_us": p95(shorts) / 1000,
        "overall_fct_p95_us": p95(fcts) / 1000,
        "collective_mean_us": (
            sum(collective_times) / len(collective_times)
        ),
        "collective_max_us": max(collective_times),
        "pfc_pause_frames": pause,
        "pfc_resume_frames": resume,
        **queue_stats(
            case / "qlen.txt", config, topology
        ),
        "status": "PASSED"
    }

    save_csv(case / "completed-flows.csv", list(completed.values()))
    save_csv(case / "phase-results.csv", phase_results)
    save_csv(case / "collective-results.csv", collective_results)

    save_json(case / "metrics.json", result)

    return result

topologies = {
    "nsu_proxy": (
        16, 1,
        repo / "evidence/sweep-v1/topologies/nsu_proxy/topology.txt"
    ),
    "independent_dual_plane": (
        64, 2,
        dual / "results/topology/topology.txt"
    )
}

results = []

for model, (hosts, rails, topology) in topologies.items():
    assert topology.is_file()

    inputs = out / "inputs" / model

    expected, fixed, empty, plan = generate_workload(
        model, hosts, rails, inputs
    )

    trace = inputs / "trace.txt"
    trace.write_text("0\n")

    for algorithm in ALGORITHMS:
        template = (
            dual / "results/cases/balanced_rails"
            / algorithm / "config.txt"
        )

        for mode in ("fixed", "synchronized"):
            case = (
                out / "cases" / model / algorithm / mode
            )
            case.mkdir(parents=True)

            config = make_config(template, case, {
                "TOPOLOGY_FILE": str(topology),
                "FLOW_FILE": str(
                    fixed if mode == "fixed" else empty
                ),
                "TRACE_FILE": str(trace)
            })

            print(
                model, algorithm.upper(), mode,
                flush=True
            )

            run_case(
                case, config,
                plan if mode == "synchronized" else None
            )

            result = validate_case(
                case, config, topology,
                expected, model, algorithm, mode
            )

            results.append(result)

            print(json.dumps(result), flush=True)

assert len(results) == 12

assert sum(
    r["completed_flows"] for r in results
) == 6720

sync = [
    r for r in results
    if r["mode"] == "synchronized"
]

assert len(sync) == 6

assert sum(
    r["dependency_checks"] for r in sync
) == 390

assert all(r["phase_overlaps"] == 0 for r in sync)

save_csv(out / "summary.csv", results)

verification = {
    "fresh_simulations": 15,
    "original_mode_regression_simulations": 3,
    "regression_raw_files_identical": 9,
    "all_reduce_simulations": 12,
    "synchronized_simulations": 6,
    "all_reduce_offered_flows": 6720,
    "all_reduce_completed_flows": 6720,
    "synchronized_dependency_checks": 390,
    "synchronized_phase_overlaps": 0,
    "all_reduce_queue_samples": sum(
        r["queue_samples"] for r in results
    ),
    "collective_completion_verification": "PASSED",
    "communication_only_model": True,
    "physical_nsu_calibration": "NOT_ESTABLISHED",
    "statistical_scope": "single_seed_supplemental_tests",
    "status": "PASSED"
}

save_json(out / "verification.json", verification)

print("\nCOLLECTIVE EXPERIMENT RESULTS")

for r in results:
    print(
        r["model"],
        r["algorithm"],
        r["mode"],
        "short_p95_us=", round(r["short_fct_p95_us"], 3),
        "collective_max_us=", round(r["collective_max_us"], 3),
        "peak_queue=", r["queue_peak_bin_kb"],
        "PFC=", r["pfc_pause_frames"],
        "overlaps=", r["phase_overlaps"]
    )

print(json.dumps(verification, indent=2))
print("COLLECTIVE SYNCHRONIZATION TESTS PASSED")
