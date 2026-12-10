# Experimental design

## Research questions

1. How do DCQCN, TIMELY and HPCC compare under
   ring-collective, incast and background workloads?
2. How does the performance change between the
   smaller and larger network models?
3. What is the effect of ECN thresholds and
   sender rate recovery settings?
4. How well do selected settings generalize
   to a held-out workload?

## Controlled comparisons

The same topology and traffic trace are supplied
to all algorithms in each comparison group.

Three deterministic workload seeds are used.
These vary workload generation, not independently
configured internal simulator RNG seeds.

The original pilot is replayed to check repeatability.

## Traffic intensity

Nominal workloads reuse the pilot workload generator.
Higher bulk-load workloads increase each bulk-flow
payload size by 50 percent.

Short-flow sizes, source and destination pairs,
flow counts and scheduled arrival times are unchanged.

The increase is in bulk offered bytes, not necessarily
a 50 percent increase in total bytes or network utilization.

## Parameter profiles

| Profile | Kmin | Kmax | AI multiplier |
|---|---:|---:|---:|
| Baseline | 400 | 1600 | 1.0 |
| ECN half | 200 | 800 | 1.0 |
| ECN double | 800 | 3200 | 1.0 |
| AI half | 400 | 1600 | 0.5 |
| AI double | 400 | 1600 | 2.0 |

ECN Pmax remains 0.2.

AI and HAI are scaled together for DCQCN and TIMELY.
Only AI is scaled for HPCC because HAI is not used
by its HPCC rate-update implementation.

ECN changes are tested for all algorithms.
The expected direct control response differs because
DCQCN uses ECN, TIMELY uses RTT and HPCC uses telemetry.

These are sensitivity tests, not an exhaustive
multi-parameter optimization.

## Development and held-out evaluation

Two workload seeds are used to evaluate candidate
settings at nominal bulk load.

The third seed is reserved for held-out evaluation.

Candidate settings must have complete flow delivery
within the queue monitoring window.

When baseline completion is valid, a candidate must
not increase mean run-level overall p95 FCT or mean
peak queue bin by more than ten percent. Total PFC
pause frames must not exceed the baseline.

The eligible candidate with the lowest mean run-level
short-flow p95 is selected.

Selected settings and baseline settings are compared
on the held-out seed at nominal and higher bulk load.

A setting is not automatically considered recommended
merely because it wins on the development workload.

## Metrics

- Completion ratio and unfinished flow counts.
- Overall and short-flow FCT.
- FCT slowdown relative to standalone estimate.
- Queue occupancy histogram statistics.
- Maximum observed queue histogram bin.
- Received PFC pause and resume frames.
- Completions outside the queue monitoring window.

The fixed short-flow threshold is 65536 bytes.

## Limitations

- NSU model uses provisional assumptions.
- RoCEv2 measurements have not been supplied.
- Larger model uses shared leaves and two spine groups.
- Ring all-reduce traffic is an open-loop approximation.
- Three workload seeds provide limited statistical power.
- Only two load levels and one-factor-at-a-time
  parameter changes are tested.
- Queue occupancy is histogram-based and sampled.
- FCT percentiles must be interpreted with completion
  ratio to avoid survivorship bias.

The actual research report must preserve these caveats.
