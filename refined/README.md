# Refined network congestion research package

CSE 598 - North South University

This package supplements the original published research.

## Network and traffic models

- Representative 16-host NSU topology.
- Independent dual-plane topology with 64 logical hosts,
  128 network endpoints, 24 switches and 192 links.
- DCQCN, TIMELY and HPCC congestion control.
- Completion-dependent 14-phase ring all-reduce.
- Many-to-one and background traffic.
- Three workload seeds and two bulk-payload loads.
- ECN threshold and sender rate-increase tuning.

## Package structure

- `source/`: original and modified simulator source and patches.
- `scripts/`: workload generators, build, audit and replay tools.
- `catalog.json`: portable input paths and reference hashes.
- `evidence/`: original supplemental experiment results.
- `audit/`: independent raw-data and tuning verification.
- `reproduction/`: fresh simulation outputs and comparisons.
- `provenance/`: build history and recovery evidence.
- `SHA256SUMS`: complete package integrity manifest.

## Requirements

Use Linux, Python 3.12 or newer and the pinned project-local
compiler and Python environment.

Prepare the legacy toolchain using the original repository's
reproduction documentation and bootstrap scripts.

The toolchain directory must contain:

    bin/micromamba
    legacy/

No GPU is required. Use absolute workspace paths without spaces.
Run as an unprivileged user.

## Verify the archived package

From the supplemental package directory:

    sha256sum -c SHA256SUMS

## Reproduce the supplemental experiments

Set REPO to the absolute original repository path.
Set TOOLCHAIN to the prepared project-local toolchain.
Set RUN to a new absolute working directory.

    bash scripts/build-refined.sh "$REPO" "$TOOLCHAIN" "$RUN/build"

    python3 scripts/audit.py "$RUN/audit"

    python3 scripts/replay.py \
        "$RUN/build/simulation" \
        "$TOOLCHAIN" \
        "$RUN/reproduction"

The replay runner executes the actual simulator using the archived
experiment settings. Only filesystem paths are remapped.

Expected result: 279 accepted supplemental experiments and
927 exact reference measurement/event file matches.

Completed replay cases are retained with checksum receipts.
An interrupted replay can reuse verified completed cases.

The original generators are retained for research provenance.
The replay runner is the supported portable reproduction path.

## Scientific results

The refined experiment campaign contains 258 cases:
108 baseline, 144 additional development tuning cases and
6 additional held-out tuning evaluations.

All 77834 offered flows completed.
5460 collective phase dependencies were independently verified.
No synchronized phase overlap was observed.

The refined campaign supports retaining baseline settings in
all 18 model/traffic/algorithm combinations.

## Limitations

The NSU proxy is not calibrated against physical university hardware.
Project 6 RoCEv2 measurements were unavailable.

The dual-plane model uses separate network endpoints and static
flow assignment, not shared host resource or adaptive rail modeling.

All-reduce represents communication dependencies, not actual
numerical tensor computation or a specific MPI/NCCL implementation.

Results are descriptive comparisons over three workload seeds.
The held-out tuning seed appeared in earlier feasibility tests.
Repeated executions are not independent statistical samples.

Reproduction has been performed on the existing Linux VPS.
An independent physical machine has not been tested.

## Recovery history

The failed collective initialization attempt and subsequent
source-integrity recovery are retained for transparency.

Source integrity checks were not disabled. The archive, original
source, modified source and experimental reference hashes are
verified during reproduction.
