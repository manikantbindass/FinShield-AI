from collections import Counter, defaultdict, deque
from datetime import timedelta
from itertools import islice, pairwise

import networkx as nx

PATTERN_TYPES = (
    "circular transfers",
    "fan-in",
    "fan-out",
    "shared device",
    "shared IP",
    "rapid transfer chains",
    "suspicious community",
)
PATTERNS_PER_TYPE = 30
NODE_LIMIT = 32


def rapid_chains(rows):
    incoming = defaultdict(deque)
    for row in rows:
        source, target, instant = row["source"], row["target"], row["occurred_at"]
        if source == target:
            continue
        transfers = incoming[source]
        cutoff = instant - timedelta(minutes=10)
        while transfers and transfers[0]["occurred_at"] < cutoff:
            transfers.popleft()
        prior = next(
            (
                item
                for item in reversed(transfers)
                if item["source"] != target and item["occurred_at"] < instant
            ),
            None,
        )
        if prior:
            yield prior, row
        incoming[target].append(row)


def analyze(rows, *, projection="relational-projection", truncated=False):
    ordered = sorted(rows, key=lambda row: (row["occurred_at"], row["tx"]))
    graph = nx.DiGraph()
    transfer_graph = nx.Graph()
    resources = {"shared device": defaultdict(set), "shared IP": defaultdict(set)}
    device_labels = {}
    for row in ordered:
        source, target = row["source"], row["target"]
        graph.add_node(source, label=row["source_label"])
        graph.add_node(target, label=row["target_label"])
        transfer_graph.add_nodes_from((source, target))
        if source != target:
            directed_count = graph.get_edge_data(source, target, {}).get("count", 0) + 1
            graph.add_edge(source, target, count=directed_count, latest=row)
            weight = transfer_graph.get_edge_data(source, target, {}).get("weight", 0) + 1
            transfer_graph.add_edge(source, target, weight=weight)
        resources["shared device"][row["device"]].add(source)
        resources["shared IP"][row["ip"]].add(source)
        device_labels[row["device"]] = row["device_label"]

    def ranked_groups(groups):
        return sorted((sorted(group) for group in groups), key=lambda group: (-len(group), group))

    components = ranked_groups(nx.connected_components(transfer_graph))
    communities = ranked_groups(
        nx.community.greedy_modularity_communities(transfer_graph, weight="weight")
        if transfer_graph.number_of_edges()
        else components
    )
    component_index = {node: i for i, group in enumerate(components, 1) for node in group}
    community_index = {node: i for i, group in enumerate(communities, 1) for node in group}
    centrality = nx.degree_centrality(transfer_graph) if len(graph) > 1 else dict.fromkeys(graph, 0)
    signals = {kind: [] for kind in PATTERN_TYPES}
    counts = Counter(dict.fromkeys(PATTERN_TYPES, 0))
    findings_by_account = defaultdict(set)

    def flag(kind, members, anchor, **evidence):
        counts[kind] += 1
        for account in members:
            findings_by_account[account].add(kind)
        if len(signals[kind]) < PATTERNS_PER_TYPE:
            signals[kind].append(
                {
                    "type": kind,
                    "nodes": members[:25],
                    "account_count": len(members),
                    "anchor": anchor,
                    "anchor_label": graph.nodes[anchor]["label"],
                    **evidence,
                }
            )

    cycles = list(islice(nx.simple_cycles(graph, length_bound=4), PATTERNS_PER_TYPE + 1))
    for cycle in cycles[:PATTERNS_PER_TYPE]:
        start = cycle.index(min(cycle))
        path = cycle[start:] + cycle[:start]
        transfers = [graph.edges[a, b]["latest"]["tx"] for a, b in pairwise([*path, path[0]])]
        flag("circular transfers", path, path[0], transaction_ids=transfers)

    for node in sorted(graph, key=lambda node: (-centrality[node], node)):
        for kind, counterparts in (
            ("fan-in", graph.predecessors(node)),
            ("fan-out", graph.successors(node)),
        ):
            members = sorted(counterparts)
            if len(members) >= 3:
                flag(kind, [node, *members], node)

    for kind, groups in resources.items():
        for entity, accounts in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            if len(accounts) >= 2:
                members = sorted(accounts, key=lambda account: (-centrality[account], account))
                label = device_labels[entity] if kind == "shared device" else f"IP {entity[:8]}"
                flag(kind, members, members[0], entity={"id": entity, "label": label})

    for first, second in rapid_chains(ordered):
        flag(
            "rapid transfer chains",
            [first["source"], first["target"], second["target"]],
            first["target"],
            transaction_ids=[first["tx"], second["tx"]],
            elapsed_seconds=(second["occurred_at"] - first["occurred_at"]).total_seconds(),
        )

    for group in communities:
        implicated = [account for account in group if findings_by_account[account]]
        kinds = set().union(*(findings_by_account[account] for account in implicated))
        if len(implicated) >= 2 and len(kinds) >= 2:
            anchor = min(
                implicated,
                key=lambda account: (
                    -len(findings_by_account[account]),
                    -centrality[account],
                    account,
                ),
            )
            flag(
                "suspicious community",
                [anchor, *(node for node in group if node != anchor)],
                anchor,
                community=community_index[anchor],
                patterns=sorted(kinds),
            )

    ranking = sorted(
        graph, key=lambda node: (-len(findings_by_account[node]), -centrality[node], node)
    )[:NODE_LIMIT]
    display = set(ranking)
    return {
        "projection": projection,
        "sample_size": len(rows),
        "truncated": truncated,
        "components": len(components),
        "communities": len(communities),
        "signal_counts": dict(counts),
        "cycles_truncated": len(cycles) > PATTERNS_PER_TYPE,
        "nodes": [
            {
                "id": node,
                "label": graph.nodes[node]["label"],
                "centrality": round(centrality[node], 4),
                "flagged": bool(findings_by_account[node]),
                "community": community_index[node],
                "component": component_index[node],
                "in_degree": graph.in_degree(node),
                "out_degree": graph.out_degree(node),
            }
            for node in ranking
        ],
        "edges": [
            {"source": source, "target": target, "count": graph.edges[source, target]["count"]}
            for source, target in sorted(graph.edges)
            if source in display and target in display
        ],
        "signals": [finding for kind in PATTERN_TYPES for finding in signals[kind]],
    }
