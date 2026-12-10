# Network topology review

This review is derived from the original simulated topology files.

| Model | Hosts | Leaves | Spines | Links | Connected |
|---|---:|---:|---:|---:|---|
| nsu_proxy | 16 | 4 | 2 | 24 | Yes |
| multi_plane | 64 | 8 | 4 | 96 | Yes |

## nsu_proxy

Link bandwidths: {'100Gbps': 24}

Link propagation delays: {'0.001ms': 24}

Single-homed hosts: 16

Multi-homed hosts: 0

| Leaf | Host links | Spine links | Access/uplink ratio |
|---:|---:|---:|---:|
| 16 | 4 | 2 | 2.0 |
| 17 | 4 | 2 | 2.0 |
| 18 | 4 | 2 | 2.0 |
| 19 | 4 | 2 | 2.0 |

## multi_plane

Link bandwidths: {'100Gbps': 96}

Link propagation delays: {'0.001ms': 96}

Single-homed hosts: 64

Multi-homed hosts: 0

| Leaf | Host links | Spine links | Access/uplink ratio |
|---:|---:|---:|---:|
| 64 | 8 | 4 | 2.0 |
| 65 | 8 | 4 | 2.0 |
| 66 | 8 | 4 | 2.0 |
| 67 | 8 | 4 | 2.0 |
| 68 | 8 | 4 | 2.0 |
| 69 | 8 | 4 | 2.0 |
| 70 | 8 | 4 | 2.0 |
| 71 | 8 | 4 | 2.0 |

## Academic limitations

NSU means North South University, Bangladesh.

The NSU proxy is an assumed model, not a validated replica
of the university computing cluster.

The larger topology uses shared leaves and spine groups.
Independent host-facing network planes have not been established.

The graph audit confirms topology consistency and connectivity.
It does not establish physical network fidelity.

Actual NSU specifications and Project 6 RoCEv2 measurements
are needed for physical calibration when available.
