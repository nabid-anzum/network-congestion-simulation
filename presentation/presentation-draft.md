# Simulating Network Congestion

MSc Research Project

## Slide 1 - Research problem

Shared network congestion increases latency and queue
occupancy. Compare DCQCN, TIMELY and HPCC.

## Slide 2 - Congestion-control algorithms

- DCQCN: ECN-based.
- TIMELY: RTT-based.
- HPCC: telemetry-based.

## Slide 3 - Network models

16-host NSU proxy and 64-host larger shared-leaf fabric.
100 Gbps links, 1 us delay and 2:1 oversubscription.
Network values are provisional assumptions.

## Slide 4 - Traffic patterns

Scheduled ring all-reduce approximation,
many-to-one incast and mixed background flows.

## Slide 5 - Experimental methodology

Three workload seeds, two load levels and five
configuration profiles. Identical paired inputs.

## Slide 6 - Experimental coverage

289 original simulation executions.
88,536 completed flow records.
286 research cases independently audited.

## Slide 7 - Short-flow performance

![Short-flow FCT](../analysis/figures/short-flow-p95.svg)

HPCC won all 12 baseline scenarios.

## Slide 8 - Overall completion time

![Overall FCT](../analysis/figures/overall-fct-p95.svg)

DCQCN won nine scenarios and TIMELY won three.

## Slide 9 - Queue occupancy

![Peak queue](../analysis/figures/peak-queue.svg)

HPCC consistently reduced sampled queue occupancy.

## Slide 10 - PFC results

![PFC](../analysis/figures/pfc-pauses.svg)

High-bulk larger-network incast pause counts:
DCQCN 394, TIMELY 433, HPCC zero.

## Slide 11 - Parameter sensitivity

![Sensitivity](../analysis/figures/parameter-sensitivity.svg)

Evaluate ECN thresholds and sender additive increase.

## Slide 12 - Held-out recommendation

![Held-out effects](../analysis/figures/heldout-effects.svg)

Earlier ECN marking for DCQCN incast:
3.44 percent and 8.79 percent short-flow improvement.

## Slide 13 - Experimental verification

692,183,072 queue samples audited.
18 exact pilot reproductions.
14 exact analysis artifact reproductions.

## Slide 14 - Clean reproducibility

Separate clean environment and simulator build.
867 matching raw measurement files.
Complete original and replayed evidence retained.

## Slide 15 - Limitations

Provisional network models.
No measured NSU or Project 6 values.
Open-loop ring approximation.
Three workload seeds and exploratory recommendations.

## Slide 16 - Conclusion

HPCC protects short flows and reduces queues.
DCQCN and TIMELY provide lower overall tail FCT
in the tested baseline scenarios.

## Slide 17 - References and repository

Zhu et al., SIGCOMM 2015.
Mittal et al., SIGCOMM 2015.
Li et al., SIGCOMM 2019.

https://github.com/nabid-anzum/network-congestion-simulation

Presentation review draft.
