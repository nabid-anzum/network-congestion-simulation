# Simulating Network Congestion

MSc research project comparing DCQCN, TIMELY and HPCC
using the official HPCC ns-3 simulator.

## Verified research coverage

| Measurement | Result |
|---|---:|
| Original simulation executions | 289 |
| Completed flow records | 88,536 |
| Independently audited research cases | 286 |
| Queue samples verified | 692,183,072 |
| Exact pilot reproductions | 18/18 |
| Exact analysis artifact reproductions | 14/14 |
| Clean replay raw measurement matches | 867/867 |

Original execution totals include smoke tests and
repeated experiments. Clean replay is separate.

## Main findings

HPCC achieved the lowest short-flow p95, mean queue
occupancy and peak queue occupancy in all 12 baseline
scenarios.

DCQCN and TIMELY achieved lower overall p95 FCT.

Earlier ECN marking for DCQCN under larger-network
incast was the supported exploratory tuning candidate.

## Experimental results

![Short-flow FCT](analysis/figures/short-flow-p95.svg)

![Overall FCT](analysis/figures/overall-fct-p95.svg)

![Peak queue](analysis/figures/peak-queue.svg)

![PFC pause frames](analysis/figures/pfc-pauses.svg)

## Academic deliverables

- [Research report draft](report/research-report.md)
- [Presentation draft](presentation/presentation-draft.md)
- [Detailed findings](analysis/findings.md)
- [All research figures](analysis/figures/)
- [Statistical tables](analysis/tables/)
- [Complete sweep results](results/sweep-summary.csv)
- [Held-out recommendations](analysis/tables/recommendations.csv)

## Actual experiment evidence

- [Smoke tests](evidence/smoke/)
- [Pilot experiments](evidence/pilot-v1/)
- [Parameter sweep experiments](evidence/sweep-v1/)
- [Original execution logs](evidence/logs/)
- [Dependency provenance](evidence/provenance/)
- [Original evidence checksums](evidence/SHA256SUMS)
- [Independent evidence verification](results/step006a-evidence-validation.json)
- [Independent queue audit](results/queue-audit.json)

## Clean reproduction evidence

- [Reproduction validation](repro/validation/)
- [Actual replayed raw outputs](repro/validation/replayed-raw/)
- [Raw measurement comparison](repro/validation/raw-replay.csv)
- [Reproduction summary](repro/validation/reproduction-summary.json)
- [Exact dependency lockfile](repro/locked-explicit.txt)

## Reproduce

    python3 evidence/verify.py
    python3 scripts/audit-raw.py
    python3 scripts/analyze.py --out analysis-reproduced

For a clean simulator build:

    bash repro/bootstrap.sh /absolute/path/to/new-workspace

To replay every experiment:

    bash repro/run-experiments.sh /absolute/path/to/new-workspace

See [complete instructions](docs/reproduction.md).

## Research methodology

- [Experimental design](docs/experiment-design.md)
- [Model assumptions](docs/modeling-assumptions.md)

NSU specifications and Project 6 RoCEv2 measurements
were unavailable. Network parameters are assumed.
The all-reduce traffic is a scheduled ring approximation.
Recommendations remain exploratory and scenario-specific.

## Upstream attribution

https://github.com/alibaba-edu/High-Precision-Congestion-Control

Pinned commit:

9f4be2a9ead8a90e8bf732c66bd758c00e58e5be

The upstream source archive and simulator license are
preserved under repro/.

## Status

Original experiments, independent data audits,
statistical analysis and same-host clean reproduction
have passed.

Academic report and presentation are review drafts.
