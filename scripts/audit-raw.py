#!/usr/bin/env python3

import argparse
import csv
import json
import math
import statistics
import sys

from collections import Counter
from decimal import Decimal
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without Python optimization.")

DEFAULT_EVIDENCE = (
    Path(__file__).resolve().parents[1] / "evidence"
)

MODES = {
    "dcqcn": 1,
    "timely": 7,
    "hpcc": 3,
}

SHORT_MAX = 65536
SAMPLE_INTERVAL = 100


def read_csv(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def read_lines(path):
    return [
        line.split()
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def read_config(path):
    config = {}

    for line in path.read_text().splitlines():
        parts = line.split(maxsplit=1)

        if len(parts) == 2:
            config[parts[0]] = parts[1]

    return config


def topology_info(path):
    lines = read_lines(path)

    nodes, switch_count, link_count = map(int, lines[0])
    switches = set(map(int, lines[1]))

    assert len(switches) == switch_count
    assert len(lines[2:]) == link_count

    edges = set()
    switch_ports = 0

    for row in lines[2:]:
        assert len(row) == 5

        a, b = map(int, row[:2])

        assert 0 <= a < nodes
        assert 0 <= b < nodes
        assert a != b

        edge = tuple(sorted((a, b)))

        assert edge not in edges
        edges.add(edge)

        switch_ports += int(a in switches)
        switch_ports += int(b in switches)

    hosts = set(range(nodes)) - switches

    return hosts, switch_ports


def expected_flows(directory, hosts):
    raw = read_lines(directory / "flow.txt")
    metadata = read_csv(directory / "expected_flows.csv")

    assert int(raw[0][0]) == len(metadata)
    assert len(raw[1:]) == len(metadata)

    expected = {}

    for line, row in zip(raw[1:], metadata):
        assert len(line) == 6

        src, dst, pg, dport, size = map(int, line[:5])

        start = int(Decimal(line[5]) * 1000000000)

        values = {
            "src": src,
            "dst": dst,
            "pg": pg,
            "dport": dport,
            "size": size,
            "start_ns": start,
        }

        for key, value in values.items():
            assert int(row[key]) == value

        assert src in hosts
        assert dst in hosts
        assert src != dst
        assert size > 0
        assert dport not in expected

        expected[dport] = values

    return expected


def verify_fct(case, expected, monitor_end):
    completed = {}

    for row in read_lines(case / "fct.txt"):
        assert len(row) == 8

        src = (int(row[0], 16) >> 8) & 65535
        dst = (int(row[1], 16) >> 8) & 65535
        port = int(row[3])

        size, start, duration, standalone = map(int, row[4:])

        assert port in expected
        assert port not in completed

        flow = expected[port]

        assert src == flow["src"]
        assert dst == flow["dst"]
        assert size == flow["size"]
        assert abs(start - flow["start_ns"]) <= 2

        assert duration > 0
        assert standalone > 0
        assert start + duration <= monitor_end

        completed[port] = {
            "duration": duration,
            "standalone": standalone,
            "finish": start + duration,
        }

    assert set(completed) == set(expected)

    saved = json.loads(
        (case / "completed_flows.json").read_text()
    )

    assert len(saved) == len(completed)
    assert {r["dport"] for r in saved} == set(completed)

    for row in saved:
        result = completed[row["dport"]]
        flow = expected[row["dport"]]

        assert row["src"] == flow["src"]
        assert row["dst"] == flow["dst"]
        assert row["size"] == flow["size"]
        assert row["fct_ns"] == result["duration"]
        assert row["standalone_ns"] == result["standalone"]
        assert row["finish_ns"] == result["finish"]

    return len(completed)


def queue_statistics(path, ports, start, end):
    timestamp = None
    histograms = {}

    for line in path.read_text().splitlines():
        if not line.strip():
            continue

        if line.startswith("time:"):
            timestamp = int(line.split()[1])
            histograms = {}
            continue

        assert timestamp is not None

        values = list(map(int, line.split()))

        assert len(values) >= 3

        port = tuple(values[:2])
        bins = values[2:]

        assert port not in histograms
        assert all(count >= 0 for count in bins)

        histograms[port] = bins

    assert timestamp == end
    assert len(histograms) == ports

    samples_per_port = (
        (end - start) // SAMPLE_INTERVAL + 1
    )

    pooled = Counter()

    for port, bins in histograms.items():
        assert sum(bins) == samples_per_port, port

        for index, count in enumerate(bins):
            if count:
                pooled[index] += count

    total = sum(pooled.values())

    assert total == ports * samples_per_port

    target = (95 * total + 99) // 100
    cumulative = 0
    p95 = None

    for index, count in sorted(pooled.items()):
        cumulative += count

        if cumulative >= target:
            p95 = index
            break

    assert p95 is not None

    return {
        "queue_samples": total,
        "queue_mean_bin_kb": (
            sum(index * count for index, count in pooled.items())
            / total
        ),
        "queue_p95_bin_kb": p95,
        "queue_max_bin_kb": max(pooled),
        "switch_ports": ports,
        "samples_per_port": samples_per_port,
    }


def equal_number(a, b):
    return math.isclose(
        float(a),
        float(b),
        rel_tol=1e-10,
        abs_tol=1e-10,
    )


def audit_matrix(root, name, expected_count, expected_total):
    base = root / name
    summary = read_csv(base / "summary.csv")

    assert len(summary) == expected_count

    results = []
    seen = set()
    groups = {}

    for row in summary:
        model = row["topology"]
        pattern = row["traffic"]
        algorithm = row["algorithm"]

        topology = base / "topologies" / model / "topology.txt"
        traffic = base / "traffic" / model / pattern
        case = base / "cases" / model / pattern

        trial = row.get("trial_seed", "pilot")
        load = row.get("load", "nominal")
        profile = row.get("profile", "baseline")

        if name == "sweep-v1":
            traffic = traffic / trial / load
            case = case / trial / load / algorithm / profile
        else:
            case = case / algorithm

        assert case not in seen
        seen.add(case)

        try:
            config = read_config(case / "config.txt")

            assert int(config["CC_MODE"]) == MODES[algorithm]

            start = int(config["QLEN_MON_START"])
            end = int(config["QLEN_MON_END"])

            assert start == 1997000000
            assert end == 2000000000

            hosts, ports = topology_info(topology)

            expected = expected_flows(traffic, hosts)

            completed = verify_fct(case, expected, end)

            queue = queue_statistics(
                case / "qlen.txt",
                ports,
                start,
                end,
            )

            metrics = json.loads(
                (case / "metrics.json").read_text()
            )

            for key in (
                "queue_samples",
                "queue_mean_bin_kb",
                "queue_p95_bin_kb",
                "queue_max_bin_kb",
            ):
                assert equal_number(queue[key], row[key]), key
                assert equal_number(queue[key], metrics[key]), key

            assert completed == int(row["completed_flows"])
            assert completed == int(row["offered_flows"])

            if name == "sweep-v1":
                assert int(config["KMIN_MAP"].split()[-1]) == int(row["ecn_kmin"])
                assert int(config["KMAX_MAP"].split()[-1]) == int(row["ecn_kmax"])

                assert config["RATE_AI"] == row["rate_ai_mbps"] + "Mb/s"
                assert config["RATE_HAI"] == row["rate_hai_mbps"] + "Mb/s"

            group = (model, pattern, trial, load)

            signature = (
                row["topology_sha256"],
                row["traffic_sha256"],
                completed,
            )

            if group in groups:
                assert groups[group] == signature
            else:
                groups[group] = signature

        except Exception as exc:
            raise RuntimeError(
                "Audit failed for " + str(case)
            ) from exc

        results.append({
            "experiment_stage": name,
            "topology": model,
            "traffic": pattern,
            "algorithm": algorithm,
            "trial_seed": trial,
            "load": load,
            "profile": profile,
            "completed_flows_verified": completed,
            **queue,
            "status": "PASSED",
        })

        if len(results) % 50 == 0:
            print(
                f"{name}: {len(results)}/{expected_count} cases audited",
                flush=True,
            )

    assert len(results) == expected_count

    assert sum(
        r["completed_flows_verified"] for r in results
    ) == expected_total

    assert len(groups) == (6 if name == "pilot-v1" else 36)

    print(
        f"{name}: {len(results)}/{expected_count} cases PASSED",
        flush=True,
    )

    return results


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--evidence",
        type=Path,
        default=DEFAULT_EVIDENCE,
    )

    parser.add_argument("--out", type=Path)

    args = parser.parse_args()

    evidence = args.evidence.resolve()

    pilot = audit_matrix(
        evidence, "pilot-v1", 18, 5514
    )

    sweep = audit_matrix(
        evidence, "sweep-v1", 268, 83016
    )

    rows = pilot + sweep

    assert len(rows) == 286

    report = {
        "pilot_cases_audited": len(pilot),
        "sweep_cases_audited": len(sweep),
        "research_cases_audited": len(rows),
        "completed_flow_identities_verified": sum(
            r["completed_flows_verified"] for r in rows
        ),
        "queue_samples_verified": sum(
            r["queue_samples"] for r in rows
        ),
        "queue_sample_interval_ns": SAMPLE_INTERVAL,
        "queue_histogram_bin_bytes": 1000,
        "queue_mean_recalculation": "PASSED",
        "queue_p95_recalculation": "PASSED",
        "queue_peak_recalculation": "PASSED",
        "flow_identity_verification": "PASSED",
        "parameter_configuration_verification": "PASSED",
        "paired_input_verification": "PASSED",
        "status": "PASSED",
    }

    assert report["completed_flow_identities_verified"] == 88530

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)

        with (args.out / "queue-audit.csv").open("x", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=list(rows[0])
            )

            writer.writeheader()
            writer.writerows(rows)

        with (args.out / "queue-audit.json").open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")

    print()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
