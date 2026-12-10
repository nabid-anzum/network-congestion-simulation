#!/usr/bin/env python3

import csv
import hashlib
import itertools
import json
import math
import sys

from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

pkg = Path(__file__).resolve().parent.parent
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=False)

root = pkg / "evidence/campaign"

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read_csv(path):
    with path.open() as f:
        return list(csv.DictReader(f))

def compare(a, b):
    if b is None:
        assert a is None or a == "", (a, b)
    else:
        assert math.isclose(
            float(a), float(b),
            rel_tol=1e-10, abs_tol=1e-9
        ), (a, b)

def p95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1]

def mean(values):
    return sum(values) / len(values)

def config(path):
    result = {}

    for line in path.read_text().splitlines():
        fields = line.split(maxsplit=1)

        if len(fields) == 2:
            result[fields[0]] = fields[1]

    return result

def identity(row):
    return (
        row["model"], row["traffic"], row["algorithm"],
        int(row["seed"]), row["load"], row["profile"]
    )

def queue_audit(path, topology, cfg):
    lines = topology.read_text().splitlines()
    nodes, switch_count, links = map(int, lines[0].split())
    switches = set(map(int, lines[1].split()))

    assert len(switches) == switch_count

    degree = Counter()

    for line in lines[2:]:
        if line.strip():
            a, b = map(int, line.split()[:2])
            degree[a] += 1
            degree[b] += 1

    assert sum(degree.values()) == 2 * links

    expected = {
        (node, port)
        for node in switches
        for port in range(1, degree[node] + 1)
    }

    start = int(cfg["QLEN_MON_START"])
    end = int(cfg["QLEN_MON_END"])
    samples_per_port = (end - start) // 100 + 1

    current = None
    seen = set()
    hist = Counter()

    for line in path.read_text().splitlines():
        fields = line.split()

        if not fields:
            continue

        if fields[0] == "time:":
            current = int(fields[1])
            continue

        if current != end:
            continue

        node, port = map(int, fields[:2])
        key = (node, port)

        assert key in expected
        assert key not in seen

        seen.add(key)

        bins = list(map(int, fields[2:]))

        assert all(v >= 0 for v in bins)
        assert sum(bins) == samples_per_port

        for index, count in enumerate(bins):
            if count:
                hist[index] += count

    assert seen == expected

    samples = sum(hist.values())

    cumulative = 0
    threshold = math.ceil(samples * .95)

    for index, count in sorted(hist.items()):
        cumulative += count

        if cumulative >= threshold:
            queue_p95 = index
            break

    return {
        "queue_samples": samples,
        "queue_mean_bin_kb": (
            sum(k * v for k, v in hist.items()) / samples
        ),
        "queue_peak_bin_kb": max(hist),
        "queue_p95_bin_kb": queue_p95
    }, nodes, switches

entries = json.loads(
    (pkg / "catalog.json").read_text()
)["cases"]

campaign_entries = [
    e for e in entries
    if e["id"].startswith("campaign/")
]

assert len(campaign_entries) == 258

recorded = {
    identity(row): row
    for row in read_csv(root / "summary.csv")
}

assert len(recorded) == 258

audited = {}

for index, entry in enumerate(campaign_entries, 1):
    case = (pkg / entry["config"]).parent

    receipt = json.loads(
        (case / "campaign-receipt.json").read_text()
    )

    key = identity(receipt["identity"])

    assert key not in audited
    assert key in recorded

    for name, digest in receipt["files"].items():
        assert sha(case / name) == digest

    actual_files = {
        p.relative_to(case).as_posix()
        for p in case.rglob("*")
        if p.is_file()
    }

    assert actual_files == (
        set(receipt["files"]) | {"campaign-receipt.json"}
    )

    cfg = config(case / "config.txt")

    for name, value in receipt["parameters"].items():
        assert cfg[name] == value

    expected = {}

    input_path = pkg / (
        entry["plan"] or entry["flow"]
    )

    rows = [
        line.split()
        for line in input_path.read_text().splitlines()
        if line.strip()
    ]

    assert int(rows[0][0]) == len(rows) - 1

    for fields in rows[1:]:
        if entry["plan"]:
            group, phase, src, dst, pg, port, size, release = map(
                int, fields
            )

            expected[port] = {
                "src": src,
                "dst": dst,
                "size": size,
                "group": group,
                "phase": phase,
                "first_release": release
            }

        else:
            src, dst, pg, port, size = map(int, fields[:5])

            expected[port] = {
                "src": src,
                "dst": dst,
                "size": size,
                "start": int(
                    Decimal(fields[5]) * 1000000000
                )
            }

    assert len(expected) == len(rows) - 1

    complete = {}

    for line in (case / "fct.txt").read_text().splitlines():
        fields = line.split()

        assert len(fields) == 8

        src, dst = [
            (int(x, 16) >> 8) & 65535 for x in fields[:2]
        ]

        sport, port, size, start, duration, standalone = map(
            int, fields[2:]
        )

        row = expected[port]

        assert port not in complete
        assert (src, dst, size) == (
            row["src"], row["dst"], row["size"]
        )

        assert duration > 0 and standalone > 0
        assert start + duration <= int(cfg["QLEN_MON_END"])

        if not entry["plan"]:
            assert abs(start - row["start"]) <= 2

        complete[port] = {
            **row,
            "port": port,
            "actual_start": start,
            "duration": duration,
            "finish": start + duration
        }

    assert set(complete) == set(expected)

    dependencies = 0
    collective_times = []
    completed_phases = 0
    group_count = 0

    if entry["plan"]:
        phases = defaultdict(list)
        events = defaultdict(list)

        for row in complete.values():
            phases[row["group"], row["phase"]].append(row)

        for event in read_csv(case / "collective-events.csv"):
            events[
                int(event["group"]), int(event["phase"])
            ].append(event)

        assert set(events) == set(phases)

        groups = sorted({g for g, p in phases})
        group_count = len(groups)

        for group in groups:
            previous = None
            first = None

            for phase in range(14):
                transfers = phases[group, phase]

                assert len(transfers) == 8

                starts = {
                    row["actual_start"] for row in transfers
                }

                assert len(starts) == 1

                start = next(iter(starts))
                finish = max(
                    row["finish"] for row in transfers
                )

                if previous is None:
                    first = start

                    assert all(
                        row["first_release"] == start
                        for row in transfers
                    )
                else:
                    assert start == previous + 1
                    dependencies += 1

                group_events = events[group, phase]

                names = (
                    ["release"] + ["flow_done"] * 8
                    + ["phase_done"]
                    + (["collective_done"] if phase == 13 else [])
                )

                assert [
                    event["event"] for event in group_events
                ] == names

                timestamps = [
                    int(event["time_ns"])
                    for event in group_events
                ]

                assert timestamps == sorted(timestamps)
                assert timestamps[0] == start
                assert timestamps[-1] == finish

                logged = {
                    int(event["dport"]): int(event["time_ns"])
                    for event in group_events
                    if event["event"] == "flow_done"
                }

                assert logged == {
                    row["port"]: row["finish"]
                    for row in transfers
                }

                previous = finish
                completed_phases += 1

            collective_times.append((previous - first) / 1000)

    queues, nodes, switches = queue_audit(
        case / "qlen.txt",
        pkg / entry["topology"],
        cfg
    )

    pauses = resumes = 0

    for line in (case / "pfc.txt").read_text().splitlines():
        timestamp, node, node_type, port, event = map(
            int, line.split()
        )

        assert 0 <= node < nodes
        assert node_type == int(node in switches)
        assert event in (0, 1)

        pauses += int(event == 1)
        resumes += int(event == 0)

    short = [
        row["duration"]
        for row in complete.values()
        if row["size"] <= 65536
    ]

    all_fct = [
        row["duration"] for row in complete.values()
    ]

    metrics = {
        "offered_flows": len(expected),
        "completed_flows": len(complete),
        "offered_bytes": sum(
            row["size"] for row in expected.values()
        ),
        "short_fct_p95_us": p95(short) / 1000,
        "overall_fct_p95_us": p95(all_fct) / 1000,
        "collective_mean_us": (
            mean(collective_times) if collective_times else None
        ),
        "collective_max_us": (
            max(collective_times) if collective_times else None
        ),
        "groups": group_count,
        "completed_phases": completed_phases,
        "dependency_checks": dependencies,
        "phase_overlaps": 0,
        "pfc_pause_frames": pauses,
        "pfc_resume_frames": resumes,
        **queues
    }

    for name, value in metrics.items():
        compare(receipt["metrics"][name], value)
        compare(recorded[key][name], value)

    audited[key] = metrics

    if index % 25 == 0 or index == 258:
        print("Independently audited:", index, "/ 258", flush=True)

assert set(audited) == set(recorded)

# Independent aggregate and parameter-selection calculations.

models = ("nsu_proxy", "independent_dual_plane")
traffic = ("all_reduce", "many_to_one", "background")
algorithms = ("dcqcn", "timely", "hpcc")
seeds = (20261210, 20261220, 20261230)
loads = ("nominal", "high_bulk")

profiles = (
    "baseline", "ecn_half", "ecn_double",
    "ai_half", "ai_double"
)

def guard(candidate, base):
    for metric in (
        "overall_fct_p95_us", "queue_peak_bin_kb"
    ):
        if candidate[metric] > 1.1 * base[metric] + 1e-9:
            return False

    if candidate["pfc_pause_frames"] > base["pfc_pause_frames"]:
        return False

    if base["collective_max_us"] is not None:
        if candidate["collective_max_us"] > (
            1.1 * base["collective_max_us"] + 1e-9
        ):
            return False

    return candidate["completed_flows"] == base["offered_flows"]

def gain(candidate, base):
    return 100 * (base - candidate) / base

aggregates = read_csv(root / "baseline-aggregates.csv")
assert len(aggregates) == 36

for row in aggregates:
    group = (
        row["model"], row["traffic"], row["algorithm"]
    )

    cases = [
        audited[(*group, seed, row["load"], "baseline")]
        for seed in seeds
    ]

    for name in (
        "short_fct_p95_us", "overall_fct_p95_us",
        "queue_mean_bin_kb", "queue_peak_bin_kb",
        "collective_max_us"
    ):
        values = [
            r[name] for r in cases if r[name] is not None
        ]

        for suffix, function in (
            ("mean", mean), ("min", min), ("max", max)
        ):
            compare(
                row[name + "_" + suffix],
                function(values) if values else None
            )

    compare(
        row["pfc_pause_frames_total"],
        sum(r["pfc_pause_frames"] for r in cases)
    )

selection_rows = {
    (r["model"], r["traffic"], r["algorithm"]): r
    for r in read_csv(root / "selections.csv")
}

recommendation_rows = {
    (r["model"], r["traffic"], r["algorithm"]): r
    for r in read_csv(root / "recommendations.csv")
}

assert len(selection_rows) == len(recommendation_rows) == 18

changed = 0
selected_count = 0

for group in itertools.product(models, traffic, algorithms):
    base = [
        audited[(*group, seed, "nominal", "baseline")]
        for seed in seeds[:2]
    ]

    base_short = mean([
        r["short_fct_p95_us"] for r in base
    ])

    eligible = []

    for profile in profiles:
        candidates = [
            audited[(*group, seed, "nominal", profile)]
            for seed in seeds[:2]
        ]

        score = mean([
            r["short_fct_p95_us"] for r in candidates
        ])

        acceptable = (
            profile == "baseline"
            or (
                gain(score, base_short) >= 1
                and all(
                    guard(c, b)
                    for c, b in zip(candidates, base)
                )
            )
        )

        if acceptable:
            eligible.append((
                score,
                mean([
                    r["overall_fct_p95_us"]
                    for r in candidates
                ]),
                max(r["queue_peak_bin_kb"] for r in candidates),
                sum(r["pfc_pause_frames"] for r in candidates),
                profile != "baseline",
                profile
            ))

    selected = min(eligible)[-1]

    assert selected == selection_rows[group]["selected_profile"]

    selected_count += int(selected != "baseline")

    effects = []
    guards = []

    for load in loads:
        baseline = audited[
            (*group, seeds[2], load, "baseline")
        ]

        candidate = audited[
            (*group, seeds[2], load, selected)
        ]

        effects.append(gain(
            candidate["short_fct_p95_us"],
            baseline["short_fct_p95_us"]
        ))

        guards.append(guard(candidate, baseline))

    supported = (
        selected != "baseline"
        and all(value >= 1 for value in effects)
        and all(guards)
    )

    recommended = selected if supported else "baseline"

    row = recommendation_rows[group]

    assert row["recommended_profile"] == recommended
    assert row["development_selected_profile"] == selected

    compare(row["nominal_improvement_pct"], effects[0])
    compare(row["high_bulk_improvement_pct"], effects[1])

    assert row["heldout_guardrails_passed"] == str(all(guards))

    changed += int(supported)

assert selected_count == 3
assert changed == 0

summary = {
    "audited_cases": len(audited),
    "completed_flows": sum(
        row["completed_flows"] for row in audited.values()
    ),
    "queue_samples": sum(
        row["queue_samples"] for row in audited.values()
    ),
    "collective_dependency_checks": sum(
        row["dependency_checks"] for row in audited.values()
    ),
    "baseline_aggregates_verified": len(aggregates),
    "development_selections_verified": len(selection_rows),
    "recommendations_verified": len(recommendation_rows),
    "changed_profiles_supported": changed,
    "raw_flow_identity_audit": "PASSED",
    "raw_queue_histogram_audit": "PASSED",
    "raw_pfc_audit": "PASSED",
    "collective_event_audit": "PASSED",
    "independent_tuning_audit": "PASSED",
    "status": "PASSED"
}

assert summary["completed_flows"] == 77834
assert summary["queue_samples"] == 1107876928
assert summary["collective_dependency_checks"] == 5460

(out / "verification.json").write_text(
    json.dumps(summary, indent=2) + "\n"
)

print(json.dumps(summary, indent=2))
print("INDEPENDENT RAW AUDIT PASSED")
