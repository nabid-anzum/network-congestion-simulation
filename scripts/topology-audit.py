#!/usr/bin/env python3

import json
import sys

from collections import Counter
from pathlib import Path

evidence = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()

def audit(model):
    original = (
        evidence / "pilot-v1/topologies"
        / model / "topology.txt"
    )

    source = (
        evidence / "sweep-v1/topologies"
        / model / "topology.txt"
    )

    assert original.read_bytes() == source.read_bytes()

    lines = [
        line.split()
        for line in source.read_text().splitlines()
        if line.strip()
    ]

    nodes, switch_count, link_count = map(int, lines[0])

    switches = set(map(int, lines[1]))
    hosts = set(range(nodes)) - switches

    assert len(switches) == switch_count
    assert switches <= set(range(nodes))
    assert len(lines[2:]) == link_count

    adjacency = {i: set() for i in range(nodes)}
    links = {}
    bandwidths = Counter()
    delays = Counter()

    for row in lines[2:]:
        assert len(row) == 5

        a, b = map(int, row[:2])

        assert a in adjacency
        assert b in adjacency
        assert a != b

        edge = tuple(sorted((a, b)))

        assert edge not in links

        links[edge] = row[2:]

        adjacency[a].add(b)
        adjacency[b].add(a)

        bandwidths[row[2]] += 1
        delays[row[3]] += 1

    visited = set()
    pending = [0]

    while pending:
        node = pending.pop()

        if node in visited:
            continue

        visited.add(node)
        pending.extend(adjacency[node] - visited)

    assert len(visited) == nodes

    leaves = {
        switch for switch in switches
        if adjacency[switch] & hosts
    }

    spines = switches - leaves

    leaf_details = []

    for leaf in sorted(leaves):
        access = adjacency[leaf] & hosts
        uplinks = adjacency[leaf] & spines

        ratio = None

        if len(bandwidths) == 1 and uplinks:
            ratio = len(access) / len(uplinks)

        leaf_details.append({
            "switch": leaf,
            "attached_hosts": sorted(access),
            "connected_spines": sorted(uplinks),
            "host_links": len(access),
            "spine_links": len(uplinks),
            "equal_speed_access_to_uplink_ratio": ratio,
        })

    result = {
        "model": model,
        "nodes": nodes,
        "hosts": len(hosts),
        "switches": len(switches),
        "inferred_leaf_switches": len(leaves),
        "inferred_spine_switches": len(spines),
        "links": link_count,
        "connected": True,
        "single_homed_hosts": sum(
            len(adjacency[h] & switches) == 1
            for h in hosts
        ),
        "multi_homed_hosts": sum(
            len(adjacency[h] & switches) > 1
            for h in hosts
        ),
        "bandwidths": dict(bandwidths),
        "propagation_delays": dict(delays),
        "leaf_details": leaf_details,
        "physical_cluster_fidelity": "NOT_ESTABLISHED",
    }

    print(json.dumps(result, indent=2))

    return result

models = [
    audit("nsu_proxy"),
    audit("multi_plane"),
]

result = {
    "topology_graph_integrity": "PASSED",
    "pilot_and_sweep_topologies_identical": True,
    "models": models,
    "nsu_definition": "North South University, Bangladesh",
    "nsu_physical_specifications": "NOT_SUPPLIED",
    "project6_rocev2_measurements": "NOT_SUPPLIED",
    "independent_host_facing_planes_verified": False,
    "status": "PASSED_WITH_MODEL_LIMITATIONS",
}

with (output / "topology-review.json").open("x") as f:
    json.dump(result, f, indent=2)
    f.write("\n")

lines = [
    "# Network topology review",
    "",
    "This review is derived from the original simulated topology files.",
    "",
    "| Model | Hosts | Leaves | Spines | Links | Connected |",
    "|---|---:|---:|---:|---:|---|",
]

for m in models:
    lines.append(
        f'| {m["model"]} | {m["hosts"]} | '
        f'{m["inferred_leaf_switches"]} | '
        f'{m["inferred_spine_switches"]} | '
        f'{m["links"]} | Yes |'
    )

for m in models:
    lines.extend([
        "",
        "## " + m["model"],
        "",
        "Link bandwidths: " + str(m["bandwidths"]),
        "",
        "Link propagation delays: " + str(m["propagation_delays"]),
        "",
        f'Single-homed hosts: {m["single_homed_hosts"]}',
        "",
        f'Multi-homed hosts: {m["multi_homed_hosts"]}',
        "",
        "| Leaf | Host links | Spine links | Access/uplink ratio |",
        "|---:|---:|---:|---:|",
    ])

    for leaf in m["leaf_details"]:
        lines.append(
            f'| {leaf["switch"]} | '
            f'{leaf["host_links"]} | '
            f'{leaf["spine_links"]} | '
            f'{leaf["equal_speed_access_to_uplink_ratio"]} |'
        )

lines.extend([
    "",
    "## Academic limitations",
    "",
    "NSU means North South University, Bangladesh.",
    "",
    "The NSU proxy is an assumed model, not a validated replica",
    "of the university computing cluster.",
    "",
    "The larger topology uses shared leaves and spine groups.",
    "Independent host-facing network planes have not been established.",
    "",
    "The graph audit confirms topology consistency and connectivity.",
    "It does not establish physical network fidelity.",
    "",
    "Actual NSU specifications and Project 6 RoCEv2 measurements",
    "are needed for physical calibration when available.",
    "",
])

with (output / "topology-review.md").open("x") as f:
    f.write("\n".join(lines))

print("TOPOLOGY GRAPH AUDIT PASSED")
