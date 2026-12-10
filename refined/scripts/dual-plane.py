#!/usr/bin/env python3

import csv
import hashlib
import json
import math
import os
import subprocess
import sys

from collections import Counter
from decimal import Decimal
from pathlib import Path

repo, engine, out = map(Path, sys.argv[1:])

sim = engine / "build-src/simulation"
tc = engine / "toolchain"
mm = tc / "bin/micromamba"

assert os.geteuid() != 0

HOSTS = 64
PLANES = 2
LEAVES = 8
SPINES = 4
ENDPOINTS = HOSTS * PLANES
SWITCHES = PLANES * (LEAVES + SPINES)
NODES = ENDPOINTS + SWITCHES

SHORT_MAX = 65536

algorithms = ("dcqcn", "timely", "hpcc")
profiles = ("single_rail", "balanced_rails")

reference = (
    repo / "evidence/sweep-v1/cases/multi_plane"
    / "many_to_one/20261230/high_bulk"
)

workload = (
    repo / "evidence/sweep-v1/traffic/multi_plane"
    / "many_to_one/20261230/high_bulk/flow.txt"
)

assert workload.is_file()

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")

def endpoint(rail, host):
    assert 0 <= rail < PLANES
    assert 0 <= host < HOSTS
    return rail * HOSTS + host

def switch_base(rail):
    return ENDPOINTS + rail * (LEAVES + SPINES)

def node_rail(node):
    assert 0 <= node < NODES
    if node < ENDPOINTS:
        return node // HOSTS
    return (node - ENDPOINTS) // (LEAVES + SPINES)

def physical_id(ip_hex):
    return (int(ip_hex, 16) >> 8) & 65535

def percentile(values, fraction):
    assert values
    values = sorted(values)
    return values[max(0, math.ceil(len(values) * fraction) - 1)]

def histogram_percentile(hist, fraction):
    threshold = math.ceil(sum(hist.values()) * fraction)
    current = 0

    for value, count in sorted(hist.items()):
        current += count
        if current >= threshold:
            return value

    raise AssertionError("Empty queue histogram")

# Generate two fully separate switching fabrics.

topology_dir = out / "topology"
topology_dir.mkdir()

topology = topology_dir / "topology.txt"
trace = topology_dir / "trace.txt"

edges = []

for rail in range(PLANES):
    base = switch_base(rail)

    for host in range(HOSTS):
        leaf = base + host // (HOSTS // LEAVES)
        edges.append((endpoint(rail, host), leaf))

    for leaf in range(LEAVES):
        for spine in range(SPINES):
            edges.append((
                base + leaf,
                base + LEAVES + spine
            ))

assert len(edges) == 192
assert len({tuple(sorted(e)) for e in edges}) == len(edges)

adjacency = {node: set() for node in range(NODES)}

for a, b in edges:
    assert node_rail(a) == node_rail(b)
    adjacency[a].add(b)
    adjacency[b].add(a)

components = []
unvisited = set(adjacency)

while unvisited:
    pending = [min(unvisited)]
    seen = set()

    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        pending.extend(adjacency[node] - seen)

    components.append(seen)
    unvisited -= seen

assert len(components) == 2
assert all(len(component) == 76 for component in components)

for node in range(ENDPOINTS):
    assert len(adjacency[node]) == 1

for rail in range(PLANES):
    base = switch_base(rail)

    for i in range(LEAVES):
        assert len(adjacency[base + i]) == 12

    for i in range(SPINES):
        assert len(adjacency[base + LEAVES + i]) == 8

with topology.open("x") as f:
    f.write(f"{NODES} {SWITCHES} {len(edges)}\n")
    f.write(" ".join(map(str, range(ENDPOINTS, NODES))) + "\n")

    for a, b in edges:
        f.write(f"{a} {b} 100Gbps 0.001ms 0\n")

# Packet tracing is disabled; queue/FCT/PFC outputs remain active.
trace.write_text("0\n")

mapping = [
    {
        "logical_host": host,
        "plane_a_endpoint": endpoint(0, host),
        "plane_b_endpoint": endpoint(1, host)
    }
    for host in range(HOSTS)
]

with (topology_dir / "host-mapping.csv").open("x", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(mapping[0]))
    writer.writeheader()
    writer.writerows(mapping)

expected_ports = {
    (node, port)
    for node in range(ENDPOINTS, NODES)
    for port in range(1, len(adjacency[node]) + 1)
}

assert len(expected_ports) == 256

metadata = {
    "model": "independent_dual_plane",
    "logical_hosts": HOSTS,
    "simulated_endpoints": ENDPOINTS,
    "switches": SWITCHES,
    "links": len(edges),
    "connected_components": [len(c) for c in components],
    "cross_plane_links": 0,
    "switch_ports_monitored": len(expected_ports),
    "link_speed_gbps": 100,
    "link_delay_us": 1,
    "oversubscription_per_plane": 2,
    "shared_host_resource_model": False,
    "routing_policy": "static_per_flow_rail_assignment",
    "graph_validation": "PASSED"
}

write_json(topology_dir / "metadata.json", metadata)

print(json.dumps(metadata, indent=2), flush=True)

# Recover the accepted logical workload, without changing its
# source, destination, size or arrival time.

lines = [
    line.split()
    for line in workload.read_text().splitlines()
    if line.strip()
]

assert int(lines[0][0]) == 63
assert len(lines[1:]) == 63

logical = []

for row in lines[1:]:
    assert len(row) == 6

    src, dst, pg, dport, size = map(int, row[:5])
    start = row[5]

    assert 0 <= src < HOSTS
    assert 0 <= dst < HOSTS
    assert src != dst
    assert size > 0

    logical.append({
        "src": src,
        "dst": dst,
        "pg": pg,
        "dport": dport,
        "size": size,
        "start_seconds": start,
        "start_ns": int(
            Decimal(start) * Decimal(1000000000)
        )
    })

assert len({r["dport"] for r in logical}) == 63
assert len({r["dst"] for r in logical}) == 1

write_json(out / "logical-workload.json", {
    "reference_sha256": sha(workload),
    "offered_flows": len(logical),
    "offered_bytes": sum(r["size"] for r in logical),
    "short_flows": sum(r["size"] <= SHORT_MAX for r in logical)
})

def prepare_traffic(profile):
    directory = out / "traffic" / profile
    directory.mkdir(parents=True)

    counters = Counter()
    mapped = []

    for row in logical:
        item = dict(row)

        category = (
            "short" if item["size"] <= SHORT_MAX else "bulk"
        )

        if profile == "single_rail":
            rail = 0
        else:
            # Balance short and bulk flows separately.
            rail = counters[category] % 2
            counters[category] += 1

        item.update({
            "rail": rail,
            "physical_src": endpoint(rail, item["src"]),
            "physical_dst": endpoint(rail, item["dst"])
        })

        mapped.append(item)

    counts = Counter(r["rail"] for r in mapped)

    if profile == "single_rail":
        assert counts == {0: 63}
    else:
        assert counts[0] > 0 and counts[1] > 0
        assert abs(counts[0] - counts[1]) <= 2

        for short in (True, False):
            balance = Counter(
                r["rail"] for r in mapped
                if (r["size"] <= SHORT_MAX) == short
            )

            assert abs(balance[0] - balance[1]) <= 1

    flow = directory / "flow.txt"

    with flow.open("x") as f:
        f.write(f"{len(mapped)}\n")

        for r in mapped:
            f.write(
                f'{r["physical_src"]} '
                f'{r["physical_dst"]} '
                f'{r["pg"]} '
                f'{r["dport"]} '
                f'{r["size"]} '
                f'{r["start_seconds"]}\n'
            )

    with (directory / "expected-flows.csv").open(
        "x", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(mapped[0]))
        writer.writeheader()
        writer.writerows(mapped)

    print(profile, "flow distribution:", dict(counts), flush=True)

    return flow, mapped

inputs = {
    profile: prepare_traffic(profile)
    for profile in profiles
}

def make_config(case, flow, algorithm):
    template = reference / algorithm / "baseline/config.txt"

    assert template.is_file()

    updates = {
        "TOPOLOGY_FILE": str(topology),
        "FLOW_FILE": str(flow),
        "TRACE_FILE": str(trace),
        "TRACE_OUTPUT_FILE": str(case / "trace.bin"),
        "FCT_OUTPUT_FILE": str(case / "fct.txt"),
        "PFC_OUTPUT_FILE": str(case / "pfc.txt"),
        "QLEN_MON_FILE": str(case / "qlen.txt"),
        "ENABLE_TRACE": "0"
    }

    content = []
    seen = Counter()

    for line in template.read_text().splitlines():
        fields = line.split(maxsplit=1)

        if fields and fields[0] in updates:
            key = fields[0]
            content.append(key + " " + updates[key])
            seen[key] += 1
        else:
            content.append(line)

    assert all(seen[key] == 1 for key in updates), seen

    config = case / "config.txt"
    config.write_text("\n".join(content) + "\n")

    values = {}

    for line in content:
        fields = line.split(maxsplit=1)
        if len(fields) == 2:
            values[fields[0]] = fields[1]

    assert int(values["CC_MODE"]) == {
        "dcqcn": 1,
        "timely": 7,
        "hpcc": 3
    }[algorithm]

    assert values["LINK_DOWN"].split() == ["0", "0", "0"]

    return config, values

def read_queue(case, config):
    snapshots = {}
    current = None

    for line in (case / "qlen.txt").read_text().splitlines():
        fields = line.split()

        if not fields:
            continue

        if fields[0] == "time:":
            current = int(fields[1])
            snapshots[current] = {}
        else:
            assert current is not None

            node, port = map(int, fields[:2])
            bins = list(map(int, fields[2:]))

            assert bins
            assert all(value >= 0 for value in bins)

            key = (node, port)
            assert key not in snapshots[current]

            snapshots[current][key] = bins

    end = int(config["QLEN_MON_END"])
    start = int(config["QLEN_MON_START"])

    assert end in snapshots

    final = snapshots[end]

    assert set(final) == expected_ports

    samples_per_port = (end - start) // 100 + 1

    histograms = [Counter(), Counter()]

    for (node, port), bins in final.items():
        assert sum(bins) == samples_per_port

        rail = node_rail(node)

        for value, count in enumerate(bins):
            if count:
                histograms[rail][value] += count

    return histograms

def evaluate(case, expected, config, algorithm, profile):
    by_port = {r["dport"]: r for r in expected}
    completed = {}

    for line in (case / "fct.txt").read_text().splitlines():
        fields = line.split()

        assert len(fields) == 8

        src = physical_id(fields[0])
        dst = physical_id(fields[1])

        sport, dport, size, start, fct, standalone = map(
            int, fields[2:]
        )

        assert dport in by_port
        assert dport not in completed

        expected_flow = by_port[dport]

        assert src == expected_flow["physical_src"]
        assert dst == expected_flow["physical_dst"]
        assert node_rail(src) == node_rail(dst)
        assert size == expected_flow["size"]
        assert abs(start - expected_flow["start_ns"]) <= 2
        assert fct > 0 and standalone > 0

        assert start + fct <= int(config["QLEN_MON_END"])

        completed[dport] = {
            **expected_flow,
            "actual_start_ns": start,
            "fct_ns": fct,
            "standalone_ns": standalone,
            "finish_ns": start + fct
        }

    assert set(completed) == set(by_port)

    pfc_pause = Counter()
    pfc_resume = Counter()

    for line in (case / "pfc.txt").read_text().splitlines():
        timestamp, node, node_type, port, event = map(
            int, line.split()
        )

        assert 0 <= node < NODES
        assert node_type == int(node >= ENDPOINTS)
        assert event in (0, 1)

        rail = node_rail(node)

        if event == 1:
            pfc_pause[rail] += 1
        else:
            pfc_resume[rail] += 1

    hist = read_queue(case, config)

    pooled = hist[0] + hist[1]

    all_fct = [
        r["fct_ns"] for r in completed.values()
    ]

    short_fct = [
        r["fct_ns"] for r in completed.values()
        if r["size"] <= SHORT_MAX
    ]

    per_rail = []

    for rail in range(PLANES):
        flows = [
            r for r in completed.values()
            if r["rail"] == rail
        ]

        peak = max(hist[rail])

        result = {
            "rail": rail,
            "completed_flows": len(flows),
            "completed_bytes": sum(
                r["size"] for r in flows
            ),
            "queue_samples": sum(hist[rail].values()),
            "queue_peak_bin_kb": peak,
            "pfc_pause_frames": pfc_pause[rail],
            "pfc_resume_frames": pfc_resume[rail]
        }

        if profile == "single_rail" and rail == 1:
            assert result["completed_flows"] == 0
            assert peak == 0
            assert pfc_pause[rail] == 0
            assert pfc_resume[rail] == 0

        per_rail.append(result)

    result = {
        "algorithm": algorithm,
        "profile": profile,
        "offered_flows": len(expected),
        "completed_flows": len(completed),
        "short_flows": len(short_fct),
        "short_fct_p95_us": percentile(short_fct, .95) / 1000,
        "overall_fct_p95_us": percentile(all_fct, .95) / 1000,
        "queue_mean_bin_kb": (
            sum(k * v for k, v in pooled.items())
            / sum(pooled.values())
        ),
        "queue_p95_bin_kb": histogram_percentile(pooled, .95),
        "queue_peak_bin_kb": max(pooled),
        "queue_samples": sum(pooled.values()),
        "pfc_pause_frames": sum(pfc_pause.values()),
        "pfc_resume_frames": sum(pfc_resume.values()),
        "plane_a_flows": per_rail[0]["completed_flows"],
        "plane_b_flows": per_rail[1]["completed_flows"],
        "plane_a_peak_queue": per_rail[0]["queue_peak_bin_kb"],
        "plane_b_peak_queue": per_rail[1]["queue_peak_bin_kb"],
        "plane_a_pfc_pauses": pfc_pause[0],
        "plane_b_pfc_pauses": pfc_pause[1],
        "status": "PASSED"
    }

    write_json(case / "completed-flows.json", list(completed.values()))
    write_json(case / "per-plane-metrics.json", per_rail)
    write_json(case / "metrics.json", result)

    return result

results = []

# Use the existing pinned and compiled simulator.
# All cases execute sequentially.

for profile in profiles:
    flow, expected = inputs[profile]

    for algorithm in algorithms:
        case = out / "cases" / profile / algorithm
        case.mkdir(parents=True)

        config, values = make_config(case, flow, algorithm)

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
            f"scratch/third {config}"
        ]

        print(
            f"Running {profile} / {algorithm.upper()}",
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
                (case / "simulation.log").read_text()[-5000:],
                flush=True
            )
            raise RuntimeError(
                f"Simulation failed: {profile}/{algorithm}; "
                f"exit={run.returncode}"
            )

        result = evaluate(
            case, expected, values, algorithm, profile
        )

        results.append(result)

        print(json.dumps(result), flush=True)

assert len(results) == 6
assert sum(r["completed_flows"] for r in results) == 378

with (out / "summary.csv").open("x", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(results[0]))
    writer.writeheader()
    writer.writerows(results)

summary = {
    "fresh_simulations": 6,
    "offered_flows": 378,
    "completed_flows": 378,
    "queue_samples": sum(r["queue_samples"] for r in results),
    "independent_switching_fabrics": 2,
    "cross_plane_links": 0,
    "single_rail_idle_plane_validation": "PASSED",
    "flow_identity_validation": "PASSED",
    "queue_histogram_validation": "PASSED",
    "pfc_validation": "PASSED",
    "physical_nsu_calibration": "NOT_ESTABLISHED",
    "shared_host_resource_model": "NOT_IMPLEMENTED",
    "statistical_scope": "supplemental_single_seed_feasibility",
    "status": "PASSED"
}

write_json(out / "verification.json", summary)

print("\nDUAL-PLANE TEST RESULTS")
print(
    "Profile | Algorithm | Short p95 us | Overall p95 us "
    "| Peak queue | PFC | Plane A/B flows"
)

for r in results:
    print(
        f'{r["profile"]} | {r["algorithm"].upper()} | '
        f'{r["short_fct_p95_us"]:.3f} | '
        f'{r["overall_fct_p95_us"]:.3f} | '
        f'{r["queue_peak_bin_kb"]} | '
        f'{r["pfc_pause_frames"]} | '
        f'{r["plane_a_flows"]}/{r["plane_b_flows"]}'
    )

print(json.dumps(summary, indent=2))
print("INDEPENDENT DUAL-PLANE FEASIBILITY TESTS PASSED")
