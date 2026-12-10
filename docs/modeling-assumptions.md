# Modeling assumptions

## NSU proxy
16 hosts, four leaf switches, two spine switches.
This is an assumed cluster model, not a measured NSU topology.

## Larger fabric
64 hosts, eight leaf switches, four spines.
Two groups of two spines represent two shared-leaf planes.
This model does not include independent host NICs per plane.

## Shared parameters
- Link bandwidth: 100 Gbps.
- Link propagation delay: 1 microsecond.
- Rack oversubscription: 2:1.
- Switch buffer: 32 MiB.
- Packet payload: 1000 bytes.
- Short flows: at most 65536 bytes.

## Workloads
- All-reduce: eight-rank rings, with 14 scheduled phases.
  Fixed phase timing is an approximation, not a synchronized
  collective implementation.
- Many-to-one: simultaneous incast toward one receiver.
- Background: deterministic randomized short and bulk flows.

The same topology and offered flows are reused for each algorithm.

## Measurements
FCT is expressed in microseconds after converting raw nanoseconds.
Queue metrics are based on 1000-byte histogram bins.
Reported bin-based queue means underestimate exact byte occupancy.
PFC counts represent received pause frames, not pause duration.
Unfinished flows are retained in completion statistics.
Completed-flow percentiles exclude unfinished flows and must
therefore be interpreted together with completion ratios.

## Limitations
Initial pilot uses one workload seed and provisional link parameters.
NSU specifications, RoCEv2 measurements, parameter sweeps and
repeated trials remain pending.

Pilot values are not final recommendations.
