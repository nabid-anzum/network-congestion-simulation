# Reproduce the research

## Verify original research evidence

From the repository root, execute:

    python3 evidence/verify.py
    python3 scripts/audit-raw.py
    python3 scripts/analyze.py --out analysis-reproduced

The first two commands audit original saved measurements.
The third regenerates the analysis tables and figures.

Use Python 3.12 or later.

## Build the simulator

Requirements:

- Linux x86_64.
- Python 3.12 or later.
- Bash, curl, taskset, nice, ionice and SHA256 tools.
- An unprivileged user.
- Adequate RAM and disk capacity.
- Internet access to pinned dependency archives.

Run:

    bash repro/bootstrap.sh /absolute/path/to/new-workspace

The workspace must not already exist.

The build uses the pinned upstream source archive,
Micromamba 2.10.0, GCC/G++ 7.3.0 and Python 2.7.15.

The corrected dependency file is:

    repro/locked-explicit.txt

The older legacy-explicit.txt is retained solely as
historical provenance. It must not be used to install
the environment.

Optional environment variables:

- MSC_MICROMAMBA_ARCHIVE: existing verified archive.
- MSC_PACKAGE_CACHE: existing package cache to copy.

No global installation is necessary.

## Replay every experiment

    bash repro/run-experiments.sh /absolute/path/to/new-workspace

The runner executes all pilot, sweep and functional tests,
then compares raw FCT, queue and PFC measurements.

## Verify the clean reproduction evidence

    cd repro/validation/replayed-raw
    sha256sum -c SHA256SUMS

The validation directory also contains package identity
checks, actual clean-build logs and raw measurement
comparison checksums.

## Acceptance scope

Clean environment reconstruction and experiment replay
were validated on the original VPS.

This demonstrates same-host reproducibility, not
guaranteed portability to every Linux environment.

Historical absolute paths in raw configurations are
preserved. Newly generated experiments use the paths
appropriate to their reproduction workspace.

The original experiments and replay executions are
not separate independent statistical workload samples.
