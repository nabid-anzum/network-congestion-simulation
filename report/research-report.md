# Simulating Network Congestion

MSc Research Project

## Abstract

This study compares DCQCN, TIMELY and HPCC using the
official HPCC network simulator. Two provisional network
models, three traffic patterns, three workload seeds
and two offered bulk-load levels were evaluated.

The original campaign comprised 289 simulation executions
and 88,536 completed flow records. All offered flows
completed.

HPCC achieved the lowest mean short-flow p95 completion
time and mean and peak queue occupancy in all 12 baseline
scenarios. DCQCN and TIMELY achieved lower overall
p95 completion times.

Earlier ECN marking for DCQCN under larger-network incast
was the only changed configuration supported by the
exploratory held-out recommendation criteria.

## 1. Introduction

Network congestion arises when traffic competes for
limited network resources. Congestion-control algorithms
adjust sender behavior to balance performance and queue
occupancy.

The objective is to investigate how different congestion
signals influence flow completion and congestion under
representative data-center workloads.

## 2. Algorithm background

DCQCN reacts to explicit congestion notification.
TIMELY reacts to measured round-trip time and delay
gradients. HPCC uses in-network telemetry to estimate
link utilization and control sending rates.

The implementations provided by the official HPCC
simulator are used throughout this study.

## 3. Methodology

The upstream source is pinned to commit:

9f4be2a9ead8a90e8bf732c66bd758c00e58e5be

The isolated compiler environment uses GCC/G++ 7.3.0
and Python 2.7.15.

### Network models

| Parameter | NSU proxy | Larger fabric |
|---|---:|---:|
| Hosts | 16 | 64 |
| Leaf switches | 4 | 8 |
| Spine switches | 2 | 4 |
| Links | 24 | 96 |
| Bandwidth per link | 100 Gbps | 100 Gbps |
| Propagation delay | 1 us | 1 us |
| Rack oversubscription | 2:1 | 2:1 |

Actual NSU network specifications were not supplied.
The larger fabric has two spine groups with shared leaves.

### Traffic patterns

- Scheduled ring all-reduce approximation.
- Simultaneous many-to-one incast.
- Randomized short and bulk background traffic.

Higher bulk load increases bulk payloads by 50 percent
while preserving short-flow sizes and arrival times.

### Experimental coverage

| Stage | Executions |
|---|---:|
| Functional smoke tests | 3 |
| Pilot experiments | 18 |
| Repeated baseline comparisons | 108 |
| Parameter sensitivity tests | 144 |
| Additional held-out experiments | 16 |
| Total original executions | 289 |

Identical topology and workload inputs are used within
paired algorithm comparisons.

### Metrics

Short flows have payloads no larger than 65,536 bytes.
FCT is measured in microseconds.
Queue occupancy is sampled every 100 ns using
1,000-byte histogram bins.
PFC counts represent received pause frames.

Descriptive statistics include means of run-level
percentiles and sample standard deviations across
three workload seeds.

## 4. Results

### Short-flow latency

![Short-flow FCT](../analysis/figures/short-flow-p95.svg)

HPCC achieved the lowest short-flow p95 in all 12
baseline scenarios.

In the larger high-bulk background workload, HPCC
reduced short-flow p95 by approximately 91.8 percent
relative to DCQCN.

### Overall flow latency

![Overall FCT](../analysis/figures/overall-fct-p95.svg)

DCQCN achieved the lowest overall p95 in nine scenarios.
TIMELY achieved the lowest in three scenarios.

HPCC's advantage for short flows does not establish
superiority for all flow sizes.

### Queue occupancy

![Mean queue](../analysis/figures/mean-queue.svg)

![Peak queue](../analysis/figures/peak-queue.svg)

HPCC achieved lower mean and peak sampled queue
occupancy in every baseline scenario.

### PFC

![PFC pause frames](../analysis/figures/pfc-pauses.svg)

Larger-network high-bulk incast recorded 394 DCQCN,
433 TIMELY and zero HPCC pause frames across three
baseline trials.

## 5. Parameter sensitivity and recommendations

![Parameter sensitivity](../analysis/figures/parameter-sensitivity.svg)

![Held-out performance](../analysis/figures/heldout-effects.svg)

Halving DCQCN ECN thresholds from 400/1600 to
200/800 improved larger-network incast short-flow p95
by 3.44 percent at nominal load and 8.79 percent at
higher bulk load on the held-out workload.

The remaining scenarios retain baseline settings under
the exploratory recommendation rule.

The rule uses a post-hoc minimum 1 percent improvement
at both held-out load levels and requires compliance
with overall FCT, queue, PFC and completion guardrails.

## 6. Verification

All 286 research cases passed independent queue
and flow identity audits.

- 88,530 research flow identities verified.
- 692,183,072 queue samples audited.
- 18 exact pilot reproductions.
- 14 exact analysis artifact reproductions.
- Separate clean compiler environment and simulator build.
- 867 matching raw measurement files in the clean replay.

Original and replayed research measurements are preserved
in the repository, with their configurations and checksums.

## 7. Limitations

Actual NSU cluster measurements were unavailable.
Project 6 RoCEv2 measurements were unavailable.
Both models use assumed link characteristics.
The larger network shares leaf switches across spine groups.
The all-reduce workload is an open-loop approximation.
Three workload seeds provide limited statistical power.
Queue measurements are sampled and histogram-based.
PFC counts do not measure pause duration.
Reproduction was tested on the same VPS.
The parameter recommendations remain exploratory.

## 8. Conclusion

HPCC is favorable for protecting short flows and reducing
queue occupancy in the tested configurations.

DCQCN and TIMELY remain favorable for overall tail FCT
in the tested workloads.

Congestion-control selection should therefore depend on
the application's performance objectives.

## References

1. Zhu et al. Congestion Control for Large-Scale RDMA
   Deployments. ACM SIGCOMM, 2015.
   https://doi.org/10.1145/2785956.2787484

2. Mittal et al. TIMELY: RTT-based Congestion Control
   for the Datacenter. ACM SIGCOMM, 2015.
   https://doi.org/10.1145/2785956.2787510

3. Li et al. HPCC: High Precision Congestion Control.
   ACM SIGCOMM, 2019.
   https://doi.org/10.1145/3341302.3342085

4. Official HPCC simulator.
   https://github.com/alibaba-edu/High-Precision-Congestion-Control

## Supporting materials

- [Detailed experimental design](../docs/experiment-design.md)
- [Numerical findings](../analysis/findings.md)
- [Original raw evidence](../evidence/)
- [Complete result tables](../analysis/tables/)
- [Clean reproduction evidence](../repro/validation/)
- [Reproduction instructions](../docs/reproduction.md)

Academic review draft. Student identification and
institutional formatting remain pending.
