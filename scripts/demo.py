#!/usr/bin/env python3

import argparse
import csv
import hashlib
import json
import os
import re
import resource
import shutil
import sys
import time

from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

MODELS = ("nsu_proxy", "multi_plane")
TRAFFIC = ("all_reduce", "many_to_one", "background")
ALGORITHMS = ("dcqcn", "timely", "hpcc")

PROFILES = (
    "baseline",
    "ecn_half",
    "ecn_double",
    "ai_half",
    "ai_double",
)

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def resource_check(workspace):
    available = next(
        int(line.split()[1])
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemAvailable:")
    )

    if available < 8 * 1024 * 1024:
        raise RuntimeError("Insufficient available RAM")

    if shutil.disk_usage(workspace).free < 10 * 1024**3:
        raise RuntimeError("Insufficient available disk")

def main():
    if os.geteuid() == 0:
        raise SystemExit("Use an unprivileged execution identity.")

    parser = argparse.ArgumentParser(
        description="Run actual HPCC ns-3 congestion simulations"
    )

    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--model", choices=MODELS, default="multi_plane")
    parser.add_argument("--traffic", choices=TRAFFIC, default="many_to_one")

    parser.add_argument(
        "--algorithm",
        choices=("all",) + ALGORITHMS,
        default="all",
    )

    parser.add_argument(
        "--profile",
        choices=PROFILES,
        default="baseline",
    )

    parser.add_argument(
        "--load",
        choices=("nominal", "high_bulk"),
        default="high_bulk",
    )

    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--name", default=None)
    parser.add_argument("--verify-reference", action="store_true")

    args = parser.parse_args()

    work = args.workspace.resolve()
    tc = work / "toolchain"
    sim = work / "build-src/simulation"

    assert work.is_dir()
    assert (tc / "bin/micromamba").is_file()
    assert (sim / "build/scratch/third").is_file()
    assert 0 <= args.seed <= 2147483647

    resource_check(work)

    cpus = sorted(os.sched_getaffinity(0))[:2]
    os.sched_setaffinity(0, cpus)

    current_nice = os.nice(0)

    if current_nice < 15:
        os.nice(15 - current_nice)

    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = 6 * 1024**3

    if soft != resource.RLIM_INFINITY:
        limit = min(limit, soft)

    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)

    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))

    os.environ.update({
        "WORK": str(work),
        "TC": str(tc),
        "SIM": str(sim),
        "MM": str(tc / "bin/micromamba"),
        "PREFIX": str(tc / "legacy"),
        "RUNS": str(work / "runs"),
        "REPO": str(REPO),
        "HOME": str(tc / "home"),
        "TMPDIR": str(tc / "tmp"),
        "XDG_CACHE_HOME": str(tc / "cache"),
        "XDG_CONFIG_HOME": str(tc / "config"),
        "XDG_DATA_HOME": str(tc / "data"),
        "MAMBA_ROOT_PREFIX": str(tc / "mamba"),
        "CONDA_PKGS_DIRS": str(tc / "mamba/pkgs"),
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    })

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(REPO / "scripts"))

    import pilot
    import sweep

    root = work / "demo-runs"

    assert not root.is_symlink()

    root.mkdir(exist_ok=True)

    name = args.name or ("demo-" + str(time.time_ns()))

    assert re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name)

    output = root / name

    output.mkdir(exist_ok=False)

    model = pilot.MODELS[args.model]

    topology, trace, ports = pilot.generate_topology(
        output / "topology", model
    )

    effective_seed = (
        args.seed
        + 100 * list(pilot.MODELS).index(args.model)
        + pilot.PATTERNS.index(args.traffic)
    )

    flows = pilot.make_flows(
        model["hosts"],
        args.traffic,
        effective_seed,
    )

    if args.load == "high_bulk":
        for flow in flows:
            if flow["size"] > pilot.SHORT_MAX:
                flow["size"] = int(flow["size"] * 1.5)

    traffic = pilot.write_flows(
        output / "traffic", flows
    )

    selected = (
        ALGORITHMS if args.algorithm == "all"
        else (args.algorithm,)
    )

    print("\nNETWORK CONGESTION SIMULATOR")
    print("Model:", args.model)
    print("Traffic:", args.traffic)
    print("Load:", args.load)
    print("Parameter profile:", args.profile)
    print("Workload seed:", effective_seed)
    print("Offered flows per algorithm:", len(flows))
    print("Simulation engine: pinned HPCC ns-3")
    print("Output directory:", output)
    print()

    results = []
    comparisons = []

    for algorithm in selected:
        resource_check(work)

        case = output / "cases" / algorithm
        case.mkdir(parents=True)

        config = pilot.create_config(
            case, topology, traffic, trace, algorithm
        )

        settings = sweep.configure_profile(
            config, algorithm, args.profile
        )

        print("Running actual simulation:", algorithm.upper(), flush=True)

        elapsed = pilot.run_case(case, config)

        metrics = pilot.parse_results(
            case, flows, ports
        )

        assert metrics["completed_flows"] == len(flows)
        assert metrics["unfinished_flows"] == 0

        result = {
            "topology": args.model,
            "traffic": args.traffic,
            "algorithm": algorithm,
            "load": args.load,
            "profile": args.profile,
            "trial_seed": args.seed,
            "workload_seed": effective_seed,
            **settings,
            **metrics,
            "runtime_seconds": round(elapsed, 3),
        }

        (case / "metrics.json").write_text(
            json.dumps(result, indent=2) + "\n"
        )

        results.append(result)

        if args.verify_reference:
            reference = (
                REPO / "evidence/sweep-v1/cases"
                / args.model / args.traffic
                / str(args.seed) / args.load
                / algorithm / args.profile
            )

            assert reference.is_dir()

            for filename in ("fct.txt", "qlen.txt", "pfc.txt"):
                original = sha(reference / filename)
                fresh = sha(case / filename)

                comparisons.append({
                    "algorithm": algorithm,
                    "file": filename,
                    "reference_sha256": original,
                    "fresh_sha256": fresh,
                    "identical": original == fresh,
                })

    with (output / "summary.csv").open("x", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)

    header = (
        "| Algorithm | Completed flows | Short p95 (us) | "
        "Overall p95 (us) | Peak queue (kB bin) | PFC pauses |"
    )

    lines = [
        "# Live demonstration results",
        "",
        f"Network: {args.model}",
        f"Traffic: {args.traffic}",
        f"Load: {args.load}",
        f"Profile: {args.profile}",
        f"Trial seed: {args.seed}",
        "",
        header,
        "|---|---:|---:|---:|---:|---:|",
    ]

    for row in results:
        lines.append(
            f'| {row["algorithm"].upper()} '
            f'| {row["completed_flows"]} '
            f'| {row["short_fct_p95_us"]:.3f} '
            f'| {row["fct_p95_us"]:.3f} '
            f'| {row["queue_max_bin_kb"]} '
            f'| {row["pfc_pause_frames"]} |'
        )

    lines += [
        "",
        "These results were generated by fresh simulator executions.",
        "Network models remain provisional.",
        "This is a repeatable demonstration, not a new independent trial.",
        "",
    ]

    (output / "comparison.md").write_text("\n".join(lines))

    matching = sum(row["identical"] for row in comparisons)

    verification = {
        "fresh_simulations": len(results),
        "completed_flow_records": sum(
            row["completed_flows"] for row in results
        ),
        "raw_files_compared": len(comparisons),
        "identical_raw_files": matching,
        "reference_comparisons": comparisons,
        "status": (
            "PASSED"
            if matching == len(comparisons)
            else "FAILED"
        ),
    }

    (output / "verification.json").write_text(
        json.dumps(verification, indent=2) + "\n"
    )

    print()
    print("\n".join(lines))
    print(json.dumps(verification, indent=2))

    assert verification["status"] == "PASSED"

    print("LIVE SIMULATION DEMONSTRATION PASSED")

if __name__ == "__main__":
    main()
