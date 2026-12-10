#!/usr/bin/env python3

import csv
import hashlib
import json
import math
import os
import random
import statistics
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

SIM = Path(os.environ["SIM"])
MM = os.environ["MM"]
PREFIX = os.environ["PREFIX"]

SEED = 20261210
SHORT_MAX = 65536

MON_START = 1997000000
MON_END = 2000000000
STOP_NS = 2001000000
FIRST_NS = 1997100000
SAMPLE_INTERVAL = 100

MODELS = {
    "nsu_proxy": {
        "hosts": 16,
        "racks": 4,
        "spines": 2,
        "planes": 1,
    },
    "multi_plane": {
        "hosts": 64,
        "racks": 8,
        "spines": 4,
        "planes": 2,
    },
}

ALGORITHMS = {
    "dcqcn": {
        "CC_MODE": 1,
        "HAS_WIN": 0,
        "VAR_WIN": 0,
        "FAST_REACT": 0,
        "ACK_HIGH_PRIO": 1,
        "RATE_AI": "20Mb/s",
        "RATE_HAI": "200Mb/s",
        "INT_MULTI": 1,
    },
    "timely": {
        "CC_MODE": 7,
        "HAS_WIN": 0,
        "VAR_WIN": 0,
        "FAST_REACT": 0,
        "ACK_HIGH_PRIO": 1,
        "RATE_AI": "100Mb/s",
        "RATE_HAI": "500Mb/s",
        "INT_MULTI": 1,
    },
    "hpcc": {
        "CC_MODE": 3,
        "HAS_WIN": 1,
        "VAR_WIN": 1,
        "FAST_REACT": 1,
        "ACK_HIGH_PRIO": 0,
        "RATE_AI": "40Mb/s",
        "RATE_HAI": "40Mb/s",
        "INT_MULTI": 4,
    },
}

PATTERNS = ("all_reduce", "many_to_one", "background")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * q) - 1)
    return ordered[index]


def mean(values):
    return statistics.mean(values) if values else None


def generate_topology(directory, model):
    directory.mkdir(parents=True)

    n = model["hosts"]
    racks = model["racks"]
    spines = model["spines"]
    per_rack = n // racks

    leaves = list(range(n, n + racks))
    cores = list(range(n + racks, n + racks + spines))
    switches = leaves + cores

    edges = [
        (host, leaves[host // per_rack])
        for host in range(n)
    ]

    edges += [
        (leaf, core)
        for leaf in leaves
        for core in cores
    ]

    assert len(set(edges)) == len(edges)
    assert per_rack == 2 * spines

    topology = directory / "topology.txt"

    with topology.open("w") as f:
        f.write(
            f"{n + len(switches)} "
            f"{len(switches)} {len(edges)}\n"
        )
        f.write(" ".join(map(str, switches)) + "\n")

        for a, b in edges:
            f.write(f"{a} {b} 100Gbps 0.001ms 0\n")

    trace = directory / "trace.txt"

    trace.write_text(
        str(n + len(switches)) + "\n" +
        " ".join(map(str, range(n + len(switches)))) + "\n"
    )

    expected_ports = sum(
        int(a in switches) + int(b in switches)
        for a, b in edges
    )

    metadata = dict(model)

    metadata.update({
        "link_count": len(edges),
        "switch_count": len(switches),
        "switch_ports": expected_ports,
        "bandwidth_gbps": 100,
        "propagation_delay_us": 1,
        "oversubscription": "2:1",
        "plane_spines": [
            cores[i:i + spines // model["planes"]]
            for i in range(0, spines, spines // model["planes"])
        ],
        "status": "provisional_model_assumptions",
    })

    (directory / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )

    return topology, trace, expected_ports


def make_flows(n, pattern, seed):
    rng = random.Random(seed)
    pending = []

    def add(src, dst, size, start, category):
        assert src != dst
        assert 0 <= src < n
        assert 0 <= dst < n
        assert MON_START <= start < MON_END

        pending.append({
            "src": src,
            "dst": dst,
            "size": size,
            "start_ns": start,
            "category": category,
        })

    if pattern == "all_reduce":
        order = list(range(n))
        rng.shuffle(order)

        for group_index in range(n // 8):
            ranks = order[group_index * 8:(group_index + 1) * 8]

            chunk = 65536 if group_index % 2 == 0 else 262144

            for phase in range(14):
                start = FIRST_NS + phase * 60000

                for i, src in enumerate(ranks):
                    add(
                        src,
                        ranks[(i + 1) % 8],
                        chunk,
                        start,
                        "ring_collective_approximation"
                    )

    elif pattern == "many_to_one":
        receiver = rng.randrange(n)

        senders = [h for h in range(n) if h != receiver]
        rng.shuffle(senders)

        for i, src in enumerate(senders):
            size = 32768 if i % 4 == 0 else 262144

            add(
                src,
                receiver,
                size,
                FIRST_NS,
                "incast"
            )

    elif pattern == "background":
        for src in range(n):
            for i in range(8):
                dst = rng.choice(
                    [host for host in range(n) if host != src]
                )

                offset = rng.randrange(600) * 1000

                size = 32768 if i % 3 == 0 else 524288

                add(
                    src,
                    dst,
                    size,
                    FIRST_NS + offset,
                    "short_probe" if size <= SHORT_MAX
                    else "background_bulk"
                )

    else:
        raise ValueError(pattern)

    pending.sort(
        key=lambda r: (
            r["start_ns"],
            r["src"],
            r["dst"]
        )
    )

    for i, flow in enumerate(pending):
        flow["dport"] = 2000 + i
        flow["pg"] = 3

    assert len(pending) > 0
    assert pending[-1]["dport"] < 65536

    return pending


def write_flows(directory, rows):
    directory.mkdir(parents=True)

    path = directory / "flow.txt"

    with path.open("w") as f:
        f.write(str(len(rows)) + "\n")

        for r in rows:
            seconds, ns = divmod(r["start_ns"], 1000000000)

            f.write(
                f'{r["src"]} {r["dst"]} {r["pg"]} '
                f'{r["dport"]} {r["size"]} '
                f'{seconds}.{ns:09d}\n'
            )

    with (directory / "expected_flows.csv").open(
        "w", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    return path


def create_config(case, topology, flow, trace, algorithm):
    template = (SIM / "mix" / "config.txt").read_text()

    values = {
        "TOPOLOGY_FILE": str(topology),
        "FLOW_FILE": str(flow),
        "TRACE_FILE": str(trace),
        "TRACE_OUTPUT_FILE": str(case / "trace.bin"),
        "FCT_OUTPUT_FILE": str(case / "fct.txt"),
        "PFC_OUTPUT_FILE": str(case / "pfc.txt"),
        "QLEN_MON_FILE": str(case / "qlen.txt"),
        "SIMULATOR_STOP_TIME": "2.001",
        "QLEN_MON_START": MON_START,
        "QLEN_MON_END": MON_END,
        "ENABLE_TRACE": 0,
        "ENABLE_QCN": 1,
        "USE_DYNAMIC_PFC_THRESHOLD": 1,
        "PACKET_PAYLOAD_SIZE": 1000,
        "ALPHA_RESUME_INTERVAL": 1,
        "RATE_DECREASE_INTERVAL": 4,
        "RP_TIMER": 300,
        "EWMA_GAIN": 0.00390625,
        "FAST_RECOVERY_TIMES": 1,
        "KMIN_MAP": "1 100000000000 400",
        "KMAX_MAP": "1 100000000000 1600",
        "PMAX_MAP": "1 100000000000 0.2",
        "BUFFER_SIZE": 32,
        "ERROR_RATE_PER_LINK": 0,
        "MIN_RATE": "1000Mb/s",
        "U_TARGET": 0.95,
        "MI_THRESH": 0,
        "MULTI_RATE": 0,
        "SAMPLE_FEEDBACK": 0,
        "GLOBAL_T": 1,
        "LINK_DOWN": "0 0 0",
    }

    values.update(ALGORITHMS[algorithm])

    lines = []
    replaced = set()

    for line in template.splitlines():
        if line.strip():
            key = line.split()[0]

            if key in values:
                line = f"{key} {values[key]}"
                replaced.add(key)

        lines.append(line)

    missing = set(values) - replaced

    if missing:
        raise RuntimeError(f"Missing config keys: {missing}")

    path = case / "config.txt"
    path.write_text("\n".join(lines) + "\n")

    return path


def queue_metrics(path, expected_ports):
    stamp = None
    ports = {}

    for line in path.read_text().splitlines():
        if not line.strip():
            continue

        if line.startswith("time:"):
            stamp = int(line.split()[1])
            ports = {}
            continue

        if stamp is None:
            raise RuntimeError("Missing queue timestamp")

        numbers = list(map(int, line.split()))
        assert len(numbers) >= 3

        port = tuple(numbers[:2])
        bins = numbers[2:]

        assert port not in ports
        assert all(x >= 0 for x in bins)

        ports[port] = bins

    if stamp != MON_END:
        raise RuntimeError(f"Unexpected final queue dump: {stamp}")

    assert len(ports) == expected_ports

    expected_samples = (
        (MON_END - MON_START) // SAMPLE_INTERVAL + 1
    )

    hist = Counter()

    for port, bins in ports.items():
        if sum(bins) != expected_samples:
            raise RuntimeError(
                f"Invalid sample count for port {port}: "
                f"{sum(bins)} != {expected_samples}"
            )

        for kb, count in enumerate(bins):
            if count:
                hist[kb] += count

    count = sum(hist.values())
    target = math.ceil(count * 0.95)

    cumulative = 0
    p95 = None

    for kb, frequency in sorted(hist.items()):
        cumulative += frequency

        if cumulative >= target:
            p95 = kb
            break

    return {
        "queue_samples": count,
        "queue_mean_bin_kb": (
            sum(k * v for k, v in hist.items()) / count
        ),
        "queue_p95_bin_kb": p95,
        "queue_max_bin_kb": max(hist),
    }


def parse_results(case, expected, expected_ports):
    expected_by_port = {r["dport"]: r for r in expected}

    completed = {}

    for line in (case / "fct.txt").read_text().splitlines():
        if not line.strip():
            continue

        row = line.split()

        if len(row) != 8:
            raise RuntimeError(f"Invalid FCT row: {row}")

        src = (int(row[0], 16) >> 8) & 65535
        dst = (int(row[1], 16) >> 8) & 65535
        port = int(row[3])
        size, start, duration, standalone = map(int, row[4:])

        assert port in expected_by_port
        assert port not in completed

        intended = expected_by_port[port]

        assert (src, dst, size) == (
            intended["src"], intended["dst"], intended["size"]
        )

        assert abs(start - intended["start_ns"]) <= 2
        assert duration > 0
        assert standalone > 0
        assert start + duration <= STOP_NS

        completed[port] = {
            **intended,
            "fct_ns": duration,
            "standalone_ns": standalone,
            "slowdown": duration / standalone,
            "finish_ns": start + duration,
        }

    durations = [
        r["fct_ns"] / 1000
        for r in completed.values()
    ]

    short = [
        r["fct_ns"] / 1000
        for r in completed.values()
        if r["size"] <= SHORT_MAX
    ]

    pfc = []

    for line in (case / "pfc.txt").read_text().splitlines():
        if line.strip():
            row = list(map(int, line.split()))

            assert len(row) == 5
            assert row[4] in (0, 1)

            pfc.append(row)

    expected_short = sum(
        r["size"] <= SHORT_MAX for r in expected
    )

    metrics = {
        "offered_flows": len(expected),
        "completed_flows": len(completed),
        "unfinished_flows": len(expected) - len(completed),
        "completion_ratio": len(completed) / len(expected),
        "offered_bytes": sum(r["size"] for r in expected),
        "completed_bytes": sum(r["size"] for r in completed.values()),
        "short_offered": expected_short,
        "short_completed": len(short),
        "fct_mean_us": mean(durations),
        "fct_p50_us": percentile(durations, 0.50),
        "fct_p95_us": percentile(durations, 0.95),
        "fct_p99_us": percentile(durations, 0.99),
        "short_fct_mean_us": mean(short),
        "short_fct_p95_us": percentile(short, 0.95),
        "short_fct_p99_us": percentile(short, 0.99),
        "mean_slowdown": mean([
            r["slowdown"] for r in completed.values()
        ]),
        "pfc_pause_frames": sum(r[4] == 1 for r in pfc),
        "pfc_resume_frames": sum(r[4] == 0 for r in pfc),
        "completed_after_queue_window": sum(
            r["finish_ns"] > MON_END for r in completed.values()
        ),
    }

    metrics.update(
        queue_metrics(case / "qlen.txt", expected_ports)
    )

    (case / "completed_flows.json").write_text(
        json.dumps(list(completed.values()), indent=2) + "\n"
    )

    return metrics


def run_case(case, config):
    command = [
        "timeout",
        "--kill-after=10s",
        "5m",
        MM,
        "--no-rc",
        "run",
        "--prefix",
        PREFIX,
        "python",
        "waf",
        "-j2",
        "--run",
        f"scratch/third {config}",
    ]

    started = time.monotonic()

    with (case / "simulation.log").open("w") as log:
        result = subprocess.run(
            command,
            cwd=SIM,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

    if result.returncode:
        print(
            (case / "simulation.log").read_text()[-6000:],
            flush=True
        )

        raise RuntimeError(
            f"Simulator returned {result.returncode}: {case}"
        )

    return time.monotonic() - started


def main():
    output = Path(sys.argv[1]).resolve()
    run_root = Path(os.environ["RUNS"]).resolve()

    if output.parent != run_root:
        raise RuntimeError("Output must be inside project runs")

    output.mkdir(exist_ok=False)

    metadata = {
        "seed": SEED,
        "models": MODELS,
        "algorithms": ALGORITHMS,
        "short_flow_max_bytes": SHORT_MAX,
        "queue_monitor_start_ns": MON_START,
        "queue_monitor_end_ns": MON_END,
        "queue_sample_interval_ns": SAMPLE_INTERVAL,
        "simulation_stop_ns": STOP_NS,
        "status": "pilot",
        "planned_cases": 18,
    }

    (output / "manifest.json").write_text(
        json.dumps(metadata, indent=2) + "\n"
    )

    results = []

    case_number = 0

    for model_index, (name, model) in enumerate(MODELS.items()):
        topology, trace, ports = generate_topology(
            output / "topologies" / name,
            model
        )

        print(
            f"MODEL {name}: "
            f'{model["hosts"]} hosts, {ports} switch ports',
            flush=True
        )

        for pattern_index, pattern in enumerate(PATTERNS):
            seed = SEED + 100 * model_index + pattern_index

            expected = make_flows(
                model["hosts"],
                pattern,
                seed
            )

            flow = write_flows(
                output / "traffic" / name / pattern,
                expected
            )

            for algorithm in ALGORITHMS:
                available = int(
                    next(
                        line.split()[1]
                        for line in Path("/proc/meminfo").read_text().splitlines()
                        if line.startswith("MemAvailable:")
                    )
                )

                if available < 8 * 1024 * 1024:
                    raise RuntimeError(
                        "Available RAM has fallen below 8 GiB"
                    )

                case_number += 1

                case = (
                    output / "cases" /
                    name / pattern / algorithm
                )

                case.mkdir(parents=True)

                config = create_config(
                    case, topology, flow, trace, algorithm
                )

                print(
                    f"[{case_number}/18] "
                    f"{name} / {pattern} / {algorithm} "
                    f"({len(expected)} flows)",
                    flush=True
                )

                elapsed = run_case(case, config)

                metrics = parse_results(case, expected, ports)

                result = {
                    "topology": name,
                    "traffic": pattern,
                    "algorithm": algorithm,
                    "workload_seed": seed,
                    "topology_sha256": sha(topology),
                    "traffic_sha256": sha(flow),
                    **metrics,
                    "runtime_seconds": round(elapsed, 3),
                }

                (case / "metrics.json").write_text(
                    json.dumps(result, indent=2) + "\n"
                )

                results.append(result)

                with (output / "summary.csv").open(
                    "w", newline=""
                ) as f:
                    writer = csv.DictWriter(
                        f, fieldnames=list(results[0])
                    )
                    writer.writeheader()
                    writer.writerows(results)

                print(
                    f'  Completed: {metrics["completed_flows"]}/'
                    f'{metrics["offered_flows"]}; '
                    f'FCT p95 us: {metrics["fct_p95_us"]}; '
                    f'queue max KB bin: {metrics["queue_max_bin_kb"]}; '
                    f'PFC pause frames: {metrics["pfc_pause_frames"]}; '
                    f'wall seconds: {elapsed:.2f}',
                    flush=True
                )

    assert len(results) == 18

    print("PILOT MATRIX EXECUTION COMPLETE", flush=True)


if __name__ == "__main__":
    main()
