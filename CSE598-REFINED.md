# Project 08 - Simulating Network Congestion

Nabid Anzum  
CSE 598 | North South University

## Start here

This is the refined research submission. The original campaign
and previously published academic documents remain available
as historical evidence.

### Deliverable 1: Simulation package

- [Refined simulation package](refined/README.md)
- [Experiment catalog](refined/catalog.json)
- [Modified simulator source](refined/source/third.cc)
- [Original campaign reproduction instructions](docs/reproduction.md)
- [Refined experiment summary](refined/evidence/campaign/summary.csv)
- [Independent audit](refined/audit/verification.json)
- [Clean-build reproduction](refined/reproduction/verification.json)

### Deliverable 2: Results report

- [Research report](submission-refined-cse598/research-report.pdf)
- [Research plots](submission-refined-cse598/figures/)
- [Recommended settings](refined/evidence/campaign/recommendations.csv)

### Additional presentation material

- [Research presentation](submission-refined-cse598/research-presentation.pptx)
- [Document validation](submission-refined-cse598/document-validation.json)
- [Report previews](submission-refined-cse598/previews/)

## Reproducing the refined experiments

Prepare the project-local legacy toolchain using the original
repository's reproduction instructions.

Use Linux, Python 3.12 or newer, and workspace paths without
spaces. Run the simulation as an unprivileged user.

Set REPO to the absolute repository path.
Set TOOLCHAIN to the prepared project-local toolchain.
Set RUN to a new writable working directory.

    cd "$REPO/refined"
    sha256sum -c SHA256SUMS

    bash scripts/build-refined.sh \
        "$REPO" "$TOOLCHAIN" "$RUN/build"

    python3 scripts/audit.py "$RUN/audit"

    python3 scripts/replay.py \
        "$RUN/build/simulation" \
        "$TOOLCHAIN" \
        "$RUN/reproduction"

Expected supplemental results:

- 279 accepted experiments replayed.
- 927 exact measurement/event file matches.
- Zero differing reference files.

The historical original-campaign reproduction uses its own
archived inputs and instructions.

## Scientific conclusion

HPCC achieved the lowest short-flow p95 FCT, mean queue
occupancy and peak queue occupancy across all 12 matched
refined baseline scenarios.

DCQCN or TIMELY achieved better overall tail completion time.
The refined parameter evaluations support retaining baseline
settings for all 18 model/traffic/algorithm combinations.

## Limitations

The representative NSU network is not calibrated against
actual university hardware.

The independent dual-plane model uses static flow assignment
and separate network endpoints. All-reduce is a dependency-aware
communication model rather than numerical tensor computation.

Results are descriptive over three workload seeds.
Independent reproduction on another physical machine is untested.

Professor acceptance and human visual review are outstanding.
