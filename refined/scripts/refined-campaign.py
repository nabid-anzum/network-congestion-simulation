#!/usr/bin/env python3

import ast
import csv
import hashlib
import itertools
import json
import math
import os
import re
import shutil
import sys
import time

from collections import Counter
from decimal import Decimal
from pathlib import Path

repo, dual, collective, sim, tc, out = map(
    lambda x: Path(x).resolve(),
    sys.argv[1:]
)

assert os.geteuid() != 0

MODELS = ("nsu_proxy", "independent_dual_plane")
PATTERNS = ("all_reduce", "many_to_one", "background")
ALGORITHMS = ("dcqcn", "timely", "hpcc")
SEEDS = (20261210, 20261220, 20261230)
TRAIN = SEEDS[:2]
HOLDOUT = SEEDS[2]
LOADS = ("nominal", "high_bulk")

PROFILES = (
    "baseline",
    "ecn_half",
    "ecn_double",
    "ai_half",
    "ai_double"
)

SHORT_MAX = 65536

# Reuse previously accepted functions without executing
# the old test script's top-level experiment loops.

helper_path = Path(__file__).with_name(
    "collective-helpers.py"
)

helper_source = helper_path.read_text()

anchor = (
    "size = 65536 if group % 2 == 0 else 393216"
)

assert helper_source.count(anchor) == 1

helper_source = helper_source.replace(
    anchor,
    "size = 65536 if group % 2 == 0 else BULK_SIZE",
    1
)

parsed = ast.parse(helper_source)

helper_tree = ast.Module(
    body=[
        node for node in parsed.body
        if isinstance(
            node,
            (ast.Import, ast.ImportFrom, ast.FunctionDef)
        )
    ],
    type_ignores=[]
)

helpers = {
    "__name__": "verified_collective_helpers",
    "sim": sim,
    "tc": tc,
    "mm": tc / "bin/micromamba",
    "FIRST_NS": 1997100000,
    "GAP_NS": 60000,
    "SHORT_MAX": SHORT_MAX,
    "SEED": HOLDOUT,
    "BULK_SIZE": 393216
}

exec(
    compile(helper_tree, str(helper_path), "exec"),
    helpers
)

read_config = helpers["read_config"]
make_config = helpers["make_config"]
run_case = helpers["run_case"]
queue_stats = helpers["queue_stats"]
topology_ports = helpers["topology_ports"]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load_json(path):
    return json.loads(path.read_text())

def write_json(path, value):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2) + "\n")
    temp.replace(path)

def write_csv(path, rows):
    assert rows

    fields = list(dict.fromkeys(
        key for row in rows for key in row
    ))

    temp = path.with_name(path.name + ".tmp")

    with temp.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    temp.replace(path)

def p95(values):
    assert values
    return sorted(values)[
        math.ceil(.95 * len(values)) - 1
    ]

def mean(values):
    return sum(values) / len(values)

def file_hashes(directory, exclude=()):
    hashes = {}

    for path in sorted(directory.rglob("*")):
        assert not path.is_symlink(), path

        if path.is_file():
            name = path.relative_to(directory).as_posix()

            if name not in exclude:
                hashes[name] = sha(path)

    return hashes

def verify_hashes(directory, expected, exclude=()):
    assert file_hashes(directory, exclude) == expected, directory

def preserve_incomplete(directory):
    failed = out / "incomplete-attempts"
    failed.mkdir(exist_ok=True)

    target = failed / (
        directory.relative_to(out).as_posix()
        .replace("/", "__")
        + "-" + str(time.time_ns())
    )

    directory.rename(target)

    print("Preserved incomplete attempt:", target, flush=True)

out.mkdir(parents=True, exist_ok=True)

ENGINE_HASH = sha(sim / "build/scratch/third")

topology_sources = {
    "nsu_proxy": (
        repo / "evidence/sweep-v1/topologies"
        / "nsu_proxy/topology.txt"
    ),
    "independent_dual_plane": (
        dual / "results/topology/topology.txt"
    )
}

topologies = {}

for model, source in topology_sources.items():
    target = out / "topologies" / model / "topology.txt"
    target.parent.mkdir(parents=True, exist_ok=True)

    if not target.exists():
        shutil.copyfile(source, target)

    assert sha(target) == sha(source)

    topologies[model] = target

experiment_design = {
    "models": list(MODELS),
    "traffic_patterns": list(PATTERNS),
    "algorithms": list(ALGORITHMS),
    "seeds": list(SEEDS),
    "development_seeds": list(TRAIN),
    "heldout_seed": HOLDOUT,
    "loads": list(LOADS),
    "profiles": list(PROFILES),
    "planned_baselines": 108,
    "planned_extra_development_runs": 144,
    "maximum_extra_heldout_runs": 36,
    "minimum_tuning_improvement_pct": 1,
    "guardrail_maximum_ratio": 1.1,
    "heldout_scope": "excluded_from_current_parameter_selection",
    "engine_sha256": ENGINE_HASH,
    "helper_source_sha256": sha(helper_path),
    "runner_sha256": sha(Path(__file__)),
    "queue_monitoring_window_ns": [
        1997000000, 2000000000
    ],
    "all_reduce": "completion_dependent_14_phase_ring",
    "rail_policy": "static_flow_assignment"
}

design_file = out / "experiment-design.json"

if design_file.exists():
    assert load_json(design_file) == experiment_design
else:
    write_json(design_file, experiment_design)

inputs_cache = {}

def prepare_inputs(model, pattern, seed, load):
    key = (model, pattern, seed, load)

    if key in inputs_cache:
        return inputs_cache[key]

    directory = (
        out / "inputs" / model / pattern / str(seed) / load
    )

    ready = directory / "input-receipt.json"

    hosts = 16 if model == "nsu_proxy" else 64
    rails = 1 if model == "nsu_proxy" else 2

    topology = topologies[model]

    if ready.exists():
        receipt = load_json(ready)

        assert receipt["topology_sha256"] == sha(topology)

        verify_hashes(
            directory, receipt["files"],
            ("input-receipt.json",)
        )

        expected = load_json(directory / "expected.json")

    else:
        if directory.exists():
            preserve_incomplete(directory)

        source_hash = None

        if pattern == "all_reduce":
            helpers["SEED"] = seed

            helpers["BULK_SIZE"] = (
                262144 if load == "nominal"
                else 393216
            )

            expected, fixed, empty, plan = (
                helpers["generate_workload"](
                    model, hosts, rails, directory
                )
            )

        else:
            directory.mkdir(parents=True)

            reference_model = (
                "nsu_proxy" if model == "nsu_proxy"
                else "multi_plane"
            )

            source = (
                repo / "evidence/sweep-v1/traffic"
                / reference_model / pattern
                / str(seed) / load / "flow.txt"
            )

            source_hash = sha(source)

            lines = [
                line.split()
                for line in source.read_text().splitlines()
                if line.strip()
            ]

            assert int(lines[0][0]) == len(lines) - 1

            expected = []
            categories = Counter()

            for fields in lines[1:]:
                assert len(fields) == 6

                src, dst, pg, dport, size = map(
                    int, fields[:5]
                )

                start = fields[5]

                assert 0 <= src < hosts
                assert 0 <= dst < hosts
                assert src != dst and size > 0

                category = (
                    "short" if size <= SHORT_MAX
                    else "bulk"
                )

                rail = categories[category] % rails
                categories[category] += 1

                expected.append({
                    "logical_src": src,
                    "logical_dst": dst,
                    "src": rail * hosts + src,
                    "dst": rail * hosts + dst,
                    "rail": rail,
                    "pg": pg,
                    "dport": dport,
                    "size": size,
                    "start_seconds": start,
                    "start_ns": int(
                        Decimal(start) * 1000000000
                    )
                })

            target_count = (
                hosts - 1 if pattern == "many_to_one"
                else hosts * 8
            )

            assert len(expected) == target_count

            if pattern == "many_to_one":
                assert len({
                    row["logical_dst"] for row in expected
                }) == 1

            if rails == 2:
                for short in (True, False):
                    counts = Counter(
                        row["rail"] for row in expected
                        if (row["size"] <= SHORT_MAX) == short
                    )

                    assert abs(counts[0] - counts[1]) <= 1

            flow = directory / "flow.txt"

            with flow.open("x") as f:
                f.write(f"{len(expected)}\n")

                for row in expected:
                    f.write(
                        f'{row["src"]} {row["dst"]} '
                        f'{row["pg"]} {row["dport"]} '
                        f'{row["size"]} '
                        f'{row["start_seconds"]}\n'
                    )

        assert len({
            row["dport"] for row in expected
        }) == len(expected)

        for row in expected:
            assert row["src"] // hosts == row["rail"]
            assert row["dst"] // hosts == row["rail"]

        (directory / "trace.txt").write_text("0\n")

        write_json(directory / "expected.json", expected)

        receipt = {
            "model": model,
            "traffic": pattern,
            "seed": seed,
            "load": load,
            "logical_hosts": hosts,
            "planes": rails,
            "offered_flows": len(expected),
            "offered_bytes": sum(
                row["size"] for row in expected
            ),
            "source_flow_sha256": source_hash,
            "topology_sha256": sha(topology),
            "files": file_hashes(directory)
        }

        write_json(ready, receipt)

    if pattern == "all_reduce":
        flow = directory / "empty-flow.txt"
        plan = directory / "collective-plan.txt"
    else:
        flow = directory / "flow.txt"
        plan = None

    assert flow.is_file()
    assert plan is None or plan.is_file()

    value = {
        "directory": directory,
        "topology": topology,
        "flow": flow,
        "plan": plan,
        "trace": directory / "trace.txt",
        "expected": expected,
        "receipt_sha256": sha(ready)
    }

    inputs_cache[key] = value
    return value

def tuning_values(template, profile):
    original = read_config(template)

    ecn_num, ecn_den = {
        "ecn_half": (1, 2),
        "ecn_double": (2, 1)
    }.get(profile, (1, 1))

    ai_num, ai_den = {
        "ai_half": (1, 2),
        "ai_double": (2, 1)
    }.get(profile, (1, 1))

    result = {}

    for key in ("KMIN_MAP", "KMAX_MAP"):
        fields = original[key].split()

        assert fields[:2] == [
            "1", "100000000000"
        ]

        value = int(fields[2])

        assert value * ecn_num % ecn_den == 0

        result[key] = (
            " ".join(fields[:2])
            + " "
            + str(value * ecn_num // ecn_den)
        )

    for key in ("RATE_AI", "RATE_HAI"):
        match = re.fullmatch(
            r"(\d+)Mb/s",
            original[key]
        )

        assert match, original[key]

        value = int(match[1])

        assert value * ai_num % ai_den == 0

        result[key] = (
            str(value * ai_num // ai_den)
            + "Mb/s"
        )

    return result

def evaluate_ordinary(case, config, inputs):
    expected = {
        row["dport"]: row
        for row in inputs["expected"]
    }

    completed = {}

    values = read_config(config)
    end = int(values["QLEN_MON_END"])

    for line in (case / "fct.txt").read_text().splitlines():
        fields = line.split()

        assert len(fields) == 8

        src, dst = (
            (int(value, 16) >> 8) & 65535
            for value in fields[:2]
        )

        sport, dport, size, start, duration, standalone = map(
            int, fields[2:]
        )

        assert dport in expected
        assert dport not in completed

        row = expected[dport]

        assert src == row["src"]
        assert dst == row["dst"]
        assert size == row["size"]
        assert abs(start - row["start_ns"]) <= 2
        assert duration > 0 and standalone > 0
        assert start + duration <= end

        completed[dport] = {
            **row,
            "actual_start_ns": start,
            "fct_ns": duration,
            "finish_ns": start + duration,
            "standalone_ns": standalone
        }

    assert set(completed) == set(expected)

    _, nodes, switch_ids = topology_ports(
        inputs["topology"]
    )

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

    all_fcts = [
        row["fct_ns"] for row in completed.values()
    ]

    shorts = [
        row["fct_ns"] for row in completed.values()
        if row["size"] <= SHORT_MAX
    ]

    write_csv(
        case / "completed-flows.csv",
        list(completed.values())
    )

    return {
        "offered_flows": len(expected),
        "completed_flows": len(completed),
        "offered_bytes": sum(
            row["size"] for row in expected.values()
        ),
        "short_fct_p95_us": p95(shorts) / 1000,
        "overall_fct_p95_us": p95(all_fcts) / 1000,
        "collective_mean_us": None,
        "collective_max_us": None,
        "groups": 0,
        "completed_phases": 0,
        "dependency_checks": 0,
        "phase_overlaps": 0,
        "pfc_pause_frames": pause,
        "pfc_resume_frames": resume,
        **queue_stats(
            case / "qlen.txt",
            config,
            inputs["topology"]
        ),
        "status": "PASSED"
    }

runs = {}
executed = 0
reused = 0

def execute(model, pattern, algorithm, seed, load, profile):
    global executed, reused

    key = (
        model, pattern, algorithm, seed, load, profile
    )

    if key in runs:
        return runs[key]

    inputs = prepare_inputs(
        model, pattern, seed, load
    )

    case = (
        out / "cases" / model / pattern
        / str(seed) / load / algorithm / profile
    )

    receipt_path = case / "campaign-receipt.json"

    identity = {
        "model": model,
        "traffic": pattern,
        "algorithm": algorithm,
        "seed": seed,
        "load": load,
        "profile": profile,
        "input_receipt_sha256": inputs["receipt_sha256"],
        "engine_sha256": ENGINE_HASH
    }

    template = (
        dual / "results/cases/balanced_rails"
        / algorithm / "config.txt"
    )

    parameters = tuning_values(template, profile)

    if receipt_path.exists():
        receipt = load_json(receipt_path)

        assert receipt["identity"] == identity
        assert receipt["parameters"] == parameters

        verify_hashes(
            case, receipt["files"],
            ("campaign-receipt.json",)
        )

        result = receipt["metrics"]
        assert result["status"] == "PASSED"

        reused += 1

        print("Reusing verified case:", key, flush=True)

    else:
        if case.exists():
            preserve_incomplete(case)

        case.mkdir(parents=True)

        config = make_config(
            template,
            case,
            {
                "TOPOLOGY_FILE": str(inputs["topology"]),
                "FLOW_FILE": str(inputs["flow"]),
                "TRACE_FILE": str(inputs["trace"]),
                **parameters
            }
        )

        print(
            f"[{len(runs)+1:03d}]",
            model, pattern, algorithm.upper(),
            seed, load, profile,
            flush=True
        )

        start_time = time.monotonic()

        run_case(
            case, config, inputs["plan"]
        )

        if pattern == "all_reduce":
            helpers["SEED"] = seed

            result = helpers["validate_case"](
                case,
                config,
                inputs["topology"],
                inputs["expected"],
                model,
                algorithm,
                "synchronized"
            )

            with (case / "phase-results.csv").open() as f:
                phases = list(csv.DictReader(f))

            assert all(
                int(row["start_ns"]) == 1997100000
                for row in phases
                if int(row["phase"]) == 0
            )

            assert result["phase_overlaps"] == 0

            assert result["dependency_checks"] == (
                result["groups"] * 13
            )

        else:
            result = evaluate_ordinary(
                case, config, inputs
            )

        assert result["offered_flows"] == (
            result["completed_flows"]
        )

        result.update({
            **identity,
            "ecn_kmin": int(
                parameters["KMIN_MAP"].split()[-1]
            ),
            "ecn_kmax": int(
                parameters["KMAX_MAP"].split()[-1]
            ),
            "rate_ai": parameters["RATE_AI"],
            "rate_hai": parameters["RATE_HAI"],
            "plane_a_flows": sum(
                row["rail"] == 0
                for row in inputs["expected"]
            ),
            "plane_b_flows": sum(
                row["rail"] == 1
                for row in inputs["expected"]
            ),
            "runtime_seconds": round(
                time.monotonic() - start_time, 3
            ),
            "status": "PASSED"
        })

        receipt = {
            "identity": identity,
            "parameters": parameters,
            "metrics": result,
            "files": file_hashes(case)
        }

        write_json(receipt_path, receipt)

        executed += 1

        print(
            "  PASSED:",
            f'{result["completed_flows"]} flows;',
            f'short p95={result["short_fct_p95_us"]:.3f} us;',
            f'peak queue={result["queue_peak_bin_kb"]};',
            f'PFC={result["pfc_pause_frames"]}',
            flush=True
        )

    runs[key] = result
    return result

def case_directory(key):
    model, pattern, algorithm, seed, load, profile = key

    return (
        out / "cases" / model / pattern
        / str(seed) / load / algorithm / profile
    )

# --------------------------------------------------
# Stage A: exact regression anchors
# --------------------------------------------------

print("\nSTAGE A: Regression anchors", flush=True)

anchors = []

for model in MODELS:
    for algorithm in ALGORITHMS:
        key = (
            model, "all_reduce", algorithm,
            HOLDOUT, "high_bulk", "baseline"
        )

        execute(*key)

        reference = (
            collective / "results/cases"
            / model / algorithm / "synchronized"
        )

        for filename in ("fct.txt", "qlen.txt", "pfc.txt"):
            a = sha(reference / filename)
            b = sha(case_directory(key) / filename)

            assert a == b, (key, filename)

            anchors.append({
                "model": model,
                "traffic": "all_reduce",
                "algorithm": algorithm,
                "file": filename,
                "reference_sha256": a,
                "campaign_sha256": b,
                "identical": True
            })

for algorithm in ALGORITHMS:
    key = (
        "independent_dual_plane",
        "many_to_one",
        algorithm,
        HOLDOUT,
        "high_bulk",
        "baseline"
    )

    execute(*key)

    reference = (
        dual / "results/cases/balanced_rails"
        / algorithm
    )

    for filename in ("fct.txt", "qlen.txt", "pfc.txt"):
        a = sha(reference / filename)
        b = sha(case_directory(key) / filename)

        assert a == b, (key, filename)

        anchors.append({
            "model": "independent_dual_plane",
            "traffic": "many_to_one",
            "algorithm": algorithm,
            "file": filename,
            "reference_sha256": a,
            "campaign_sha256": b,
            "identical": True
        })

assert len(anchors) == 27

write_csv(out / "regression-anchors.csv", anchors)

print("Regression anchors: 27/27 IDENTICAL", flush=True)

# --------------------------------------------------
# Stage B: full baseline matrix
# --------------------------------------------------

print("\nSTAGE B: 108 baseline experiments", flush=True)

baseline = {}

for key in itertools.product(
    MODELS, PATTERNS, ALGORITHMS, SEEDS, LOADS
):
    baseline[key] = execute(*key, "baseline")

assert len(baseline) == 108

assert sum(
    row["completed_flows"]
    for row in baseline.values()
) == 33084

write_csv(
    out / "baseline-summary.csv",
    list(baseline.values())
)

# --------------------------------------------------
# Stage C: development tuning
# --------------------------------------------------

print(
    "\nSTAGE C: 144 additional development experiments",
    flush=True
)

development = []

for model, pattern, algorithm, seed, profile in (
    itertools.product(
        MODELS, PATTERNS, ALGORITHMS,
        TRAIN, PROFILES[1:]
    )
):
    development.append(
        execute(
            model, pattern, algorithm,
            seed, "nominal", profile
        )
    )

assert len(development) == 144

assert sum(
    row["completed_flows"]
    for row in development
) == 44112

write_csv(
    out / "development-summary.csv",
    development
)

# --------------------------------------------------
# Stage D: select candidates using development seeds
# --------------------------------------------------

def guardrail(candidate, base):
    if candidate["completed_flows"] != base["offered_flows"]:
        return False

    for name in (
        "overall_fct_p95_us",
        "queue_peak_bin_kb"
    ):
        if candidate[name] > 1.10 * base[name] + 1e-9:
            return False

    if candidate["pfc_pause_frames"] > base["pfc_pause_frames"]:
        return False

    if base["collective_max_us"] is not None:
        if (
            candidate["collective_max_us"]
            > 1.10 * base["collective_max_us"] + 1e-9
        ):
            return False

    return True

def improvement(candidate, base):
    assert base > 0
    return 100 * (base - candidate) / base

training_scores = []
selections = []

for group in itertools.product(
    MODELS, PATTERNS, ALGORITHMS
):
    bases = [
        runs[(*group, seed, "nominal", "baseline")]
        for seed in TRAIN
    ]

    baseline_short = mean([
        row["short_fct_p95_us"] for row in bases
    ])

    eligible = []

    for profile in PROFILES:
        candidates = [
            runs[(*group, seed, "nominal", profile)]
            for seed in TRAIN
        ]

        score = mean([
            row["short_fct_p95_us"] for row in candidates
        ])

        gain = improvement(score, baseline_short)

        guards = all(
            guardrail(candidate, base)
            for candidate, base in zip(candidates, bases)
        )

        accepted = (
            profile == "baseline"
            or (guards and gain >= 1)
        )

        row = {
            "model": group[0],
            "traffic": group[1],
            "algorithm": group[2],
            "profile": profile,
            "development_short_p95_us": score,
            "development_improvement_pct": gain,
            "guardrails_passed": guards,
            "eligible": accepted,
            "development_overall_p95_us": mean([
                r["overall_fct_p95_us"]
                for r in candidates
            ]),
            "development_peak_queue": max(
                r["queue_peak_bin_kb"]
                for r in candidates
            ),
            "development_pfc_total": sum(
                r["pfc_pause_frames"]
                for r in candidates
            )
        }

        training_scores.append(row)

        if accepted:
            eligible.append(row)

    winner = min(
        eligible,
        key=lambda r: (
            r["development_short_p95_us"],
            r["development_overall_p95_us"],
            r["development_peak_queue"],
            r["development_pfc_total"],
            r["profile"] != "baseline",
            r["profile"]
        )
    )

    selections.append({
        "model": group[0],
        "traffic": group[1],
        "algorithm": group[2],
        "selected_profile": winner["profile"],
        "development_improvement_pct": (
            winner["development_improvement_pct"]
        )
    })

assert len(training_scores) == 90
assert len(selections) == 18

write_csv(out / "training-scores.csv", training_scores)
write_csv(out / "selections.csv", selections)

print("\nDevelopment selections:", flush=True)

for row in selections:
    print(row, flush=True)

# --------------------------------------------------
# Stage E: held-out validation at both loads
# --------------------------------------------------

print("\nSTAGE E: Held-out tuning validation", flush=True)

heldout = []
recommendations = []
additional_heldout = 0

for selection in selections:
    group = (
        selection["model"],
        selection["traffic"],
        selection["algorithm"]
    )

    profile = selection["selected_profile"]
    effects = []

    for load in LOADS:
        base = runs[
            (*group, HOLDOUT, load, "baseline")
        ]

        candidate = execute(
            *group, HOLDOUT, load, profile
        )

        additional_heldout += int(profile != "baseline")

        gain = improvement(
            candidate["short_fct_p95_us"],
            base["short_fct_p95_us"]
        )

        guards = guardrail(candidate, base)

        row = {
            "model": group[0],
            "traffic": group[1],
            "algorithm": group[2],
            "load": load,
            "selected_profile": profile,
            "baseline_short_p95_us": (
                base["short_fct_p95_us"]
            ),
            "selected_short_p95_us": (
                candidate["short_fct_p95_us"]
            ),
            "short_p95_improvement_pct": gain,
            "baseline_overall_p95_us": (
                base["overall_fct_p95_us"]
            ),
            "selected_overall_p95_us": (
                candidate["overall_fct_p95_us"]
            ),
            "baseline_peak_queue": (
                base["queue_peak_bin_kb"]
            ),
            "selected_peak_queue": (
                candidate["queue_peak_bin_kb"]
            ),
            "baseline_pfc_pauses": (
                base["pfc_pause_frames"]
            ),
            "selected_pfc_pauses": (
                candidate["pfc_pause_frames"]
            ),
            "baseline_collective_max_us": (
                base["collective_max_us"]
            ),
            "selected_collective_max_us": (
                candidate["collective_max_us"]
            ),
            "guardrails_passed": guards
        }

        effects.append(row)
        heldout.append(row)

    supported = (
        profile != "baseline"
        and all(
            r["guardrails_passed"]
            and r["short_p95_improvement_pct"] >= 1
            for r in effects
        )
    )

    recommended = profile if supported else "baseline"

    selected_parameters = runs[
        (*group, HOLDOUT, "nominal", recommended)
    ]

    recommendations.append({
        "model": group[0],
        "traffic": group[1],
        "algorithm": group[2],
        "development_selected_profile": profile,
        "recommended_profile": recommended,
        "nominal_improvement_pct": (
            effects[0]["short_p95_improvement_pct"]
        ),
        "high_bulk_improvement_pct": (
            effects[1]["short_p95_improvement_pct"]
        ),
        "heldout_guardrails_passed": all(
            r["guardrails_passed"] for r in effects
        ),
        "recommended_ecn_kmin": (
            selected_parameters["ecn_kmin"]
        ),
        "recommended_ecn_kmax": (
            selected_parameters["ecn_kmax"]
        ),
        "recommended_rate_ai": (
            selected_parameters["rate_ai"]
        ),
        "recommended_rate_hai": (
            selected_parameters["rate_hai"]
        ),
        "decision": (
            "candidate_supported_exploratory"
            if supported
            else "retain_baseline"
        )
    })

assert len(heldout) == 36
assert len(recommendations) == 18
assert len(runs) == 252 + additional_heldout

write_csv(out / "heldout-comparison.csv", heldout)
write_csv(out / "recommendations.csv", recommendations)

# --------------------------------------------------
# Stage F: final aggregate results
# --------------------------------------------------

rows = list(runs.values())

assert all(
    row["status"] == "PASSED"
    and row["completed_flows"] == row["offered_flows"]
    for row in rows
)

assert all(
    row["phase_overlaps"] == 0
    for row in rows
)

write_csv(out / "summary.csv", rows)

aggregates = []

for group in itertools.product(
    MODELS, PATTERNS, ALGORITHMS, LOADS
):
    model, pattern, algorithm, load = group

    values = [
        baseline[
            (model, pattern, algorithm, seed, load)
        ]
        for seed in SEEDS
    ]

    row = {
        "model": model,
        "traffic": pattern,
        "algorithm": algorithm,
        "load": load,
        "runs": len(values)
    }

    for metric in (
        "short_fct_p95_us",
        "overall_fct_p95_us",
        "queue_mean_bin_kb",
        "queue_peak_bin_kb",
        "collective_max_us"
    ):
        numbers = [
            r[metric] for r in values
            if r[metric] is not None
        ]

        row[metric + "_mean"] = (
            mean(numbers) if numbers else None
        )

        row[metric + "_min"] = (
            min(numbers) if numbers else None
        )

        row[metric + "_max"] = (
            max(numbers) if numbers else None
        )

    row["pfc_pause_frames_total"] = sum(
        r["pfc_pause_frames"] for r in values
    )

    aggregates.append(row)

assert len(aggregates) == 36

write_csv(out / "baseline-aggregates.csv", aggregates)

rankings = []

for model, pattern, load in itertools.product(
    MODELS, PATTERNS, LOADS
):
    matching = [
        r for r in aggregates
        if r["model"] == model
        and r["traffic"] == pattern
        and r["load"] == load
    ]

    assert len(matching) == 3

    metrics = [
        "short_fct_p95_us_mean",
        "overall_fct_p95_us_mean",
        "queue_mean_bin_kb_mean",
        "queue_peak_bin_kb_mean",
        "pfc_pause_frames_total"
    ]

    if pattern == "all_reduce":
        metrics.append("collective_max_us_mean")

    for metric in metrics:
        best = min(r[metric] for r in matching)

        winners = [
            r["algorithm"] for r in matching
            if math.isclose(
                r[metric], best,
                rel_tol=1e-12, abs_tol=1e-12
            )
        ]

        rankings.append({
            "model": model,
            "traffic": pattern,
            "load": load,
            "metric": metric,
            "best_algorithms": ",".join(winners),
            "best_value": best
        })

assert len(rankings) == 64

write_csv(out / "metric-rankings.csv", rankings)

summary = {
    "campaign_executions": len(rows),
    "fresh_executions_this_invocation": executed,
    "verified_cases_reused_this_invocation": reused,
    "baseline_executions": 108,
    "additional_development_executions": 144,
    "additional_heldout_executions": additional_heldout,
    "regression_anchor_files_identical": len(anchors),
    "offered_flows": sum(
        r["offered_flows"] for r in rows
    ),
    "completed_flows": sum(
        r["completed_flows"] for r in rows
    ),
    "queue_samples": sum(
        r["queue_samples"] for r in rows
    ),
    "collective_dependency_checks": sum(
        r["dependency_checks"] for r in rows
    ),
    "synchronized_phase_overlaps": 0,
    "baseline_aggregate_rows": len(aggregates),
    "metric_rankings": len(rankings),
    "recommendations": len(recommendations),
    "supported_changed_profiles": sum(
        r["decision"] == "candidate_supported_exploratory"
        for r in recommendations
    ),
    "prior_successful_executions": 609,
    "total_successful_recorded_executions": (
        609 + len(rows)
    ),
    "physical_nsu_calibration": "NOT_ESTABLISHED",
    "heldout_scope": (
        "excluded_from_current_parameter_selection"
    ),
    "statistical_scope": (
        "three_seed_descriptive_matched_experiments"
    ),
    "status": "PASSED"
}

assert summary["offered_flows"] == summary["completed_flows"]
assert 252 <= summary["campaign_executions"] <= 288
assert executed + reused == len(rows)

write_json(out / "verification.json", summary)

print("\n========================================")
print("REFINED EXPERIMENT CAMPAIGN RESULTS")
print("========================================")

print("\nRECOMMENDED SETTINGS:")

for row in recommendations:
    print(
        row["model"],
        row["traffic"],
        row["algorithm"],
        row["recommended_profile"],
        row["decision"],
        flush=True
    )

print("\nVERIFICATION:")
print(json.dumps(summary, indent=2))

print("REFINED CAMPAIGN PASSED")
