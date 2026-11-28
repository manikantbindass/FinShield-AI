from collections import defaultdict, deque
from datetime import timedelta
from functools import lru_cache

import networkx as nx
from neo4j import GraphDatabase
from sqlalchemy import select

from apps.api import schema_v1 as s
from apps.api.config import settings

LIMIT = 3000

# Both sides of every relationship are bound to the authenticated organization.
PROJECT = """
UNWIND $rows AS row
MERGE (source:Account {org: $org, id: row.source})
SET source.label = row.source_label
MERGE (target:Account {org: $org, id: row.target})
SET target.label = row.target_label
MERGE (customer:Customer {org: $org, id: row.customer})
MERGE (device:Device {org: $org, id: row.device})
MERGE (address:IPAddress {org: $org, id: row.ip})
MERGE (beneficiary:Beneficiary {org: $org, id: row.beneficiary})
MERGE (payment:Transaction {org: $org, id: row.tx})
SET payment.occurred_at = row.occurred_at
MERGE (customer)-[:OWNS]->(source)
MERGE (source)-[:SENT]->(payment)
MERGE (payment)-[:PAID]->(beneficiary)
MERGE (beneficiary)-[:CREDITS]->(target)
MERGE (source)-[:USED]->(device)
MERGE (source)-[:CONNECTED_FROM]->(address)
FOREACH (merchant_id IN CASE WHEN row.merchant IS NULL THEN [] ELSE [row.merchant] END |
    MERGE (merchant:Merchant {org: $org, id: merchant_id})
    MERGE (source)-[:SHOPS_AT]->(merchant))
"""
READ = """
UNWIND $ids AS id
MATCH (source:Account {org: $org})-[:SENT]->(payment:Transaction {org: $org, id: id})
      -[:PAID]->(:Beneficiary {org: $org})-[:CREDITS]->(target:Account {org: $org})
RETURN payment.id AS tx, source.id AS source, target.id AS target
"""


@lru_cache
def driver(uri, username, password):
    return GraphDatabase.driver(
        uri, auth=(username, password), connection_timeout=3, max_transaction_retry_time=3
    )


def transaction_rows(db, org_id, account_ids=None):
    source, target = s.accounts.alias("source"), s.accounts.alias("target")
    t, b = s.transactions, s.beneficiaries
    query = (
        select(
            t.c.id.label("tx"),
            t.c.device_id.label("device"),
            t.c.ip_id.label("ip"),
            t.c.merchant_id.label("merchant"),
            t.c.occurred_at,
            b.c.id.label("beneficiary"),
            source.c.id.label("source"),
            source.c.label.label("source_label"),
            source.c.customer_id.label("customer"),
            target.c.id.label("target"),
            target.c.label.label("target_label"),
        )
        .select_from(
            t.join(source, t.c.account_id == source.c.id)
            .join(b, t.c.beneficiary_id == b.c.id)
            .join(target, b.c.account_id == target.c.id)
        )
        .where(t.c.org_id == org_id)
        .order_by(t.c.occurred_at.desc(), t.c.id)
        .limit(LIMIT + 1)
    )
    if account_ids:
        query = query.where(source.c.id.in_(account_ids) | target.c.id.in_(account_ids))
    return [dict(row) for row in db.execute(query).mappings()]


def topology(rows, org_id):
    config = settings()
    if not config.neo4j_uri or not rows:
        return rows, "relational-projection"
    graph = driver(config.neo4j_uri, config.neo4j_user, config.neo4j_password)
    payload = [{k: str(v) if v is not None else None for k, v in row.items()} for row in rows]

    def project(tx):
        tx.run(PROJECT, org=str(org_id), rows=payload).consume()
        return tx.run(READ, org=str(org_id), ids=[row["tx"] for row in payload]).data()

    with graph.session() as session:
        edges = {edge["tx"]: edge for edge in session.execute_write(project)}
    return [{**row, **edges[str(row["tx"])]} for row in payload], "neo4j"


def analyze(rows, *, projection="relational-projection", truncated=False):
    graph = nx.DiGraph()
    devices, ips, outgoing = defaultdict(set), defaultdict(set), defaultdict(deque)
    rapid = set()
    for row in sorted(rows, key=lambda item: item["occurred_at"]):
        source, target = str(row["source"]), str(row["target"])
        graph.add_node(source, label=row["source_label"])
        graph.add_node(target, label=row["target_label"])
        graph.add_edge(
            source,
            target,
            count=graph.get_edge_data(source, target, {}).get(
                "count",
                0,
            )
            + 1,
        )
        devices[str(row["device"])].add(source)
        ips[str(row["ip"])].add(source)
        instant = row["occurred_at"]
        cutoff = instant - timedelta(minutes=10)
        incoming = outgoing[source]
        while incoming and incoming[0][0] < cutoff:
            incoming.popleft()
        if any(prior != target and instant > timestamp for timestamp, prior in incoming):
            rapid.add(source)
        outgoing[target].append((instant, source))
    communities = (
        list(nx.community.greedy_modularity_communities(graph.to_undirected()))
        if graph.number_of_edges()
        else []
    )
    community_by_node = {node: index for index, group in enumerate(communities) for node in group}
    centrality = nx.degree_centrality(graph) if graph else {}
    signals = []

    def flag(kind, nodes):
        if len(signals) < 200:
            signals.append({"type": kind, "nodes": sorted(nodes)[:25]})

    # Enumerate a bounded sample of short loops in the time-window projection.
    for index, cycle in enumerate(nx.simple_cycles(graph, length_bound=4)):
        if index == 30:
            break
        flag("circular transfers", cycle)
    for node in graph:
        if graph.in_degree(node) >= 3:
            flag("fan-in", [node, *graph.predecessors(node)])
        if graph.out_degree(node) >= 3:
            flag("fan-out", [node, *graph.successors(node)])
    for groups, label in ((devices, "shared device"), (ips, "shared IP")):
        for group in groups.values():
            if len(group) >= 2:
                flag(label, group)
    if rapid:
        flag("rapid transfer chains", rapid)
    signal_nodes = {node for signal in signals for node in signal["nodes"]}
    for group in communities:
        if len(group & signal_nodes) >= 2:
            flag("suspicious community", group)
    ranking = sorted(graph, key=lambda node: (node not in signal_nodes, -centrality[node], node))
    display = set(ranking[:32])
    return {
        "projection": projection,
        "sample_size": len(rows),
        "truncated": truncated,
        "components": nx.number_weakly_connected_components(graph),
        "communities": len(communities),
        "nodes": [
            {
                "id": node,
                "label": graph.nodes[node]["label"],
                "centrality": round(centrality[node], 4),
                "flagged": node in signal_nodes,
                "community": community_by_node.get(node),
            }
            for node in ranking[:32]
        ],
        "edges": [
            {"source": a, "target": b, "count": data["count"]}
            for a, b, data in graph.edges(data=True)
            if a in display and b in display
        ],
        "signals": signals,
    }


def network(db, org_id, account_ids=None):
    rows = transaction_rows(db, org_id, account_ids)
    linked, backend = topology(rows[:LIMIT], org_id)
    instants = {str(row["tx"]): row["occurred_at"] for row in rows[:LIMIT]}
    for row in linked:
        row["occurred_at"] = instants[str(row["tx"])]
    return analyze(linked, projection=backend, truncated=len(rows) > LIMIT)
