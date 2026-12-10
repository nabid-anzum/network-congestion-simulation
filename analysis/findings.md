# Research findings

Derived from the verified simulator measurements.

## Baseline comparison

FCT entries are means of run-level p95 statistics.
Peak queues are means of observed maximum histogram bins.
PFC entries are totals over three workload seeds.

| Model | Traffic | Load | Algorithm | Short p95 (us) | Overall p95 (us) | Peak queue (kB bin) | PFC pauses |
|---|---|---|---|---:|---:|---:|---:|
| multi_plane | all_reduce | high_bulk | DCQCN | 109.189 | 203.269 | 2232.667 | 0 |
| multi_plane | all_reduce | nominal | DCQCN | 59.394 | 93.564 | 1083.667 | 0 |
| multi_plane | all_reduce | high_bulk | HPCC | 42.701 | 522.378 | 426.667 | 0 |
| multi_plane | all_reduce | nominal | HPCC | 40.860 | 150.990 | 451.333 | 0 |
| multi_plane | all_reduce | high_bulk | TIMELY | 114.533 | 209.127 | 2305.333 | 0 |
| multi_plane | all_reduce | nominal | TIMELY | 59.992 | 95.690 | 1097.333 | 0 |
| multi_plane | background | high_bulk | DCQCN | 398.976 | 770.830 | 5491.667 | 0 |
| multi_plane | background | nominal | DCQCN | 187.607 | 309.057 | 3033.000 | 0 |
| multi_plane | background | high_bulk | HPCC | 32.620 | 941.826 | 291.333 | 0 |
| multi_plane | background | nominal | HPCC | 31.320 | 607.922 | 267.667 | 0 |
| multi_plane | background | high_bulk | TIMELY | 443.820 | 677.523 | 5710.333 | 0 |
| multi_plane | background | nominal | TIMELY | 197.403 | 300.080 | 3165.667 | 0 |
| multi_plane | many_to_one | high_bulk | DCQCN | 430.660 | 1577.171 | 11255.000 | 394 |
| multi_plane | many_to_one | nominal | DCQCN | 409.040 | 1071.703 | 9830.000 | 16 |
| multi_plane | many_to_one | high_bulk | HPCC | 317.619 | 1736.471 | 4198.000 | 0 |
| multi_plane | many_to_one | nominal | HPCC | 317.619 | 1175.273 | 4198.000 | 0 |
| multi_plane | many_to_one | high_bulk | TIMELY | 474.432 | 1601.628 | 11413.333 | 433 |
| multi_plane | many_to_one | nominal | TIMELY | 415.712 | 1084.288 | 9882.333 | 24 |
| nsu_proxy | all_reduce | high_bulk | DCQCN | 57.762 | 101.848 | 668.333 | 0 |
| nsu_proxy | all_reduce | nominal | DCQCN | 43.255 | 58.574 | 371.333 | 0 |
| nsu_proxy | all_reduce | high_bulk | HPCC | 33.313 | 212.475 | 259.000 | 0 |
| nsu_proxy | all_reduce | nominal | HPCC | 30.999 | 74.330 | 220.000 | 0 |
| nsu_proxy | all_reduce | high_bulk | TIMELY | 59.043 | 103.558 | 685.000 | 0 |
| nsu_proxy | all_reduce | nominal | TIMELY | 43.655 | 59.193 | 374.333 | 0 |
| nsu_proxy | background | high_bulk | DCQCN | 358.123 | 694.307 | 2852.000 | 0 |
| nsu_proxy | background | nominal | DCQCN | 169.232 | 247.960 | 1434.667 | 0 |
| nsu_proxy | background | high_bulk | HPCC | 32.647 | 829.235 | 177.000 | 0 |
| nsu_proxy | background | nominal | HPCC | 30.761 | 521.882 | 182.667 | 0 |
| nsu_proxy | background | high_bulk | TIMELY | 397.962 | 593.895 | 3128.667 | 0 |
| nsu_proxy | background | nominal | TIMELY | 175.113 | 251.747 | 1504.000 | 0 |
| nsu_proxy | many_to_one | high_bulk | DCQCN | 92.956 | 376.023 | 1985.667 | 0 |
| nsu_proxy | many_to_one | nominal | DCQCN | 86.552 | 256.354 | 1344.000 | 0 |
| nsu_proxy | many_to_one | high_bulk | HPCC | 71.289 | 437.399 | 604.000 | 0 |
| nsu_proxy | many_to_one | nominal | HPCC | 71.289 | 300.755 | 604.000 | 0 |
| nsu_proxy | many_to_one | high_bulk | TIMELY | 94.091 | 380.475 | 2000.667 | 0 |
| nsu_proxy | many_to_one | nominal | TIMELY | 87.519 | 259.365 | 1354.667 | 0 |

## Held-out parameter evaluation

All development-selected settings are retained in the tables.
An exploratory recommendation requires at least 1% short-flow
p95 improvement at both held-out load levels and compliance
with the completion, queue, overall FCT and PFC guardrails.
This post-hoc recommendation rule is not independent confirmation.

| Model | Traffic | Algorithm | Selected profile | Nominal improvement | Higher-load improvement | Decision |
|---|---|---|---|---:|---:|---|
| nsu_proxy | all_reduce | dcqcn | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | all_reduce | timely | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | all_reduce | hpcc | ai_double | 0.00% | -2.96% | retain_baseline_insufficient_generalization |
| nsu_proxy | many_to_one | dcqcn | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | many_to_one | timely | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | many_to_one | hpcc | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | background | dcqcn | ecn_double | -1.16% | -8.62% | retain_baseline_insufficient_generalization |
| nsu_proxy | background | timely | baseline | 0.00% | 0.00% | retain_baseline |
| nsu_proxy | background | hpcc | ai_half | -3.30% | 2.31% | retain_baseline_insufficient_generalization |
| multi_plane | all_reduce | dcqcn | ecn_half | 0.00% | 0.17% | retain_baseline_insufficient_generalization |
| multi_plane | all_reduce | timely | baseline | 0.00% | 0.00% | retain_baseline |
| multi_plane | all_reduce | hpcc | ai_double | 0.90% | -0.31% | retain_baseline_insufficient_generalization |
| multi_plane | many_to_one | dcqcn | ecn_half | 3.44% | 8.79% | candidate_supported_exploratory |
| multi_plane | many_to_one | timely | baseline | 0.00% | 0.00% | retain_baseline |
| multi_plane | many_to_one | hpcc | ai_double | 0.00% | 0.00% | retain_baseline_insufficient_generalization |
| multi_plane | background | dcqcn | baseline | 0.00% | 0.00% | retain_baseline |
| multi_plane | background | timely | baseline | 0.00% | 0.00% | retain_baseline |
| multi_plane | background | hpcc | ai_double | -5.55% | 4.34% | retain_baseline_insufficient_generalization |

## Limitations

- The NSU topology and link values are provisional assumptions.
- Project 6 RoCEv2 measurements were unavailable.
- The larger network uses shared leaves and two spine groups.
- Ring traffic is an open-loop all-reduce approximation.
- Only three workload seeds were evaluated.
- Error bars are sample SD, not confidence intervals.
- Results do not establish statistical significance.
- Queue occupancy is sampled and histogram-based.
- PFC frame counts do not measure pause duration.
- Parameter recommendations are scenario-specific and exploratory.
