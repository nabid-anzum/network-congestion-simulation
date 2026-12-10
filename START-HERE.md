# Simulating Network Congestion

MSc Research Project
North South University, Bangladesh

## Project overview

This is a working network simulation research package
comparing DCQCN, TIMELY and HPCC using the official
HPCC ns-3 simulator.

It includes executable simulation software, experiment
automation, original measurements, independent verification,
reproduction tools and academic review drafts.

No website deployment is required.

## Verified experimental coverage

| Item | Result |
|---|---:|
| Original simulation executions | 289 |
| Clean reproduction executions | 289 |
| Fresh live demonstration executions | 3 |
| Total executions including repetitions | 581 |
| Original completed flow records | 88,536 |
| Independently audited research cases | 286 |
| Independently audited queue samples | 692,183,072 |
| Matching clean reproduction raw files | 867/867 |
| Matching live demonstration raw files | 9/9 |

Reproduction and demonstration runs are not additional
independent statistical workload trials.

## Academic deliverables

- [Research report review draft](report/research-report.md)
- [Presentation review draft](presentation/presentation-draft.md)
- [Research findings](analysis/findings.md)
- [All seven research figures](analysis/figures/)
- [Statistical result tables](analysis/tables/)
- [Parameter recommendations](analysis/tables/recommendations.csv)

## Actual research evidence

- [Original smoke tests](evidence/smoke/)
- [Original pilot experiments](evidence/pilot-v1/)
- [Original parameter sweeps](evidence/sweep-v1/)
- [Original build and experiment logs](evidence/logs/)
- [Independent measurement audit](results/queue-audit.json)
- [Clean reproduction results](repro/validation/)
- [Actual reproduced measurements](repro/validation/replayed-raw/)
- [Fresh live demonstration evidence](demo-evidence/)
- [Live demonstration comparison](demo-evidence/comparison.md)

## Verify the published evidence

From the repository root:

    sha256sum -c results/final-publication-manifest.sha256

    python3 evidence/verify.py

    python3 scripts/audit-raw.py

The original historical publication manifest is also retained.

## Reproduce the simulator and experiments

See [reproduction instructions](docs/reproduction.md).

    bash repro/bootstrap.sh /absolute/path/to/new-workspace

    bash repro/run-experiments.sh /absolute/path/to/new-workspace

## Live demonstration

See [live demonstration instructions](docs/live-demo.md).

The demonstration interface supports configurable network,
traffic pattern, algorithm, parameter profile, offered load
and workload seed.

    python3 scripts/demo.py --help

Example:

    python3 scripts/demo.py \
        --workspace /absolute/path/to/workspace \
        --model multi_plane \
        --traffic many_to_one \
        --algorithm all \
        --load high_bulk \
        --profile baseline \
        --seed 20261230 \
        --verify-reference

Run under an unprivileged execution account.

## Main research findings

HPCC achieved the lowest short-flow p95 and mean and peak
queue occupancy across all 12 baseline scenarios.

DCQCN and TIMELY achieved lower overall p95 FCT.

Earlier ECN marking is an exploratory supported setting
for DCQCN under the tested larger-network incast scenario.

## Modeling limitations

- [Topology review](docs/topology-review.md)
- [Experimental design](docs/experiment-design.md)
- [Modeling assumptions](docs/modeling-assumptions.md)

The North South University topology is a provisional proxy.
Actual university cluster measurements were not supplied.

The larger topology uses shared leaves and spine groups,
not a verified independent multi-plane physical network.

The ring workload is an open-loop all-reduce approximation.

The academic report and presentation remain review drafts.
