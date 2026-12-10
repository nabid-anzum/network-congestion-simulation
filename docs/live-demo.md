# Live demonstration

This project is a working network simulator and research
experiment package for an MSc project at North South University.

## What is being demonstrated?

The official HPCC ns-3 simulator runs actual discrete-event
network simulations.

The demonstration runner allows selection of:

- Network model.
- Traffic pattern.
- Congestion-control algorithm.
- Offered bulk-load level.
- ECN or rate-increase parameter profile.
- Workload seed.

## Running the demonstration

First prepare a simulator workspace using the documented
bootstrap procedure.

From the repository root, as an unprivileged user:

    python3 scripts/demo.py --help

To compare all three algorithms:

    ionice -c 3 python3 scripts/demo.py \
        --workspace /absolute/path/to/workspace \
        --model multi_plane \
        --traffic many_to_one \
        --algorithm all \
        --load high_bulk \
        --profile baseline \
        --seed 20261230 \
        --verify-reference

The simulator generates new FCT, PFC and queue measurements.

The verification option compares fresh raw measurement hashes
with an existing research case. Use it only for a configuration
that exists in the published experimental evidence.

## Demonstration evidence

The demo-evidence directory contains:

- Actual execution output.
- Original demonstration configuration files.
- Generated topology and workload.
- Raw FCT, queue and PFC measurements.
- Per-algorithm metrics.
- Comparison table.
- Reference verification results.
- SHA256 checksums.

The demonstration runs are repeated measurements and are not
additional independent statistical trials.

## Academic limitations

NSU means North South University, Bangladesh.

The current NSU proxy uses provisional assumptions.
Actual university cluster specifications remain unavailable.
The larger model shares leaves between two spine groups.
The all-reduce workload is an open-loop approximation.

The application is a simulator, not a physical network deployment.

A website, public port or domain name is not required.
