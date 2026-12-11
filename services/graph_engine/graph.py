from functools import lru_cache

from neo4j import GraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from sqlalchemy import or_, select

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import aware
from services.graph_engine.patterns import analyze as analyze

LIMIT = 3_000
DIRECT_LIMIT = 6
NEARBY_LIMIT = 4

# Tenant identity is part of every node match, including both account owners.
PROJECT = """
UNWIND $rows AS row
MERGE (source:Account {org: $org, id: row.source})
SET source.label = row.source_label
MERGE (target:Account {org: $org, id: row.target})
SET target.label = row.target_label
MERGE (owner:Customer {org: $org, id: row.source_customer})
MERGE (recipient:Customer {org: $org, id: row.target_customer})
MERGE (device:Device {org: $org, id: row.device})
SET device.label = row.device_label
MERGE (address:IPAddress {org: $org, id: row.ip})
MERGE (beneficiary:Beneficiary {org: $org, id: row.beneficiary})
SET beneficiary.label = row.beneficiary_label
MERGE (payment:Transaction {org: $org, id: row.tx})
SET payment.occurred_at = datetime(row.occurred_at)
MERGE (owner)-[:OWNS]->(source)
MERGE (recipient)-[:OWNS]->(target)
MERGE (source)-[:SENT]->(payment)
MERGE (payment)-[:PAID]->(beneficiary)
MERGE (beneficiary)-[:CREDITS]->(target)
MERGE (source)-[:USED]->(device)
MERGE (source)-[:CONNECTED_FROM]->(address)
MERGE (payment)-[:VIA_DEVICE]->(device)
MERGE (payment)-[:VIA_IP]->(address)
FOREACH (merchant_id IN CASE WHEN row.merchant IS NULL THEN [] ELSE [row.merchant] END |
    MERGE (merchant:Merchant {org: $org, id: merchant_id})
    SET merchant.label = row.merchant_label
    MERGE (source)-[:SHOPS_AT]->(merchant)
    MERGE (payment)-[:AT_MERCHANT]->(merchant))
"""
READ = """
UNWIND $ids AS id
MATCH (source:Account {org: $org})-[:SENT]->(payment:Transaction {org: $org, id: id})
      -[:PAID]->(beneficiary:Beneficiary {org: $org})-[:CREDITS]->(target:Account {org: $org})
MATCH (owner:Customer {org: $org})-[:OWNS]->(source)
MATCH (recipient:Customer {org: $org})-[:OWNS]->(target)
MATCH (source)-[:USED]->(device:Device {org: $org})<-[:VIA_DEVICE]-(payment)
MATCH (source)-[:CONNECTED_FROM]->(address:IPAddress {org: $org})<-[:VIA_IP]-(payment)
OPTIONAL MATCH (source)-[:SHOPS_AT]->(merchant:Merchant {org: $org})<-[:AT_MERCHANT]-(payment)
RETURN payment.id AS tx, source.id AS source, source.label AS source_label,
       target.id AS target, target.label AS target_label, owner.id AS source_customer,
       recipient.id AS target_customer, beneficiary.id AS beneficiary,
       beneficiary.label AS beneficiary_label, device.id AS device, device.label AS device_label,
       address.id AS ip, merchant.id AS merchant, merchant.label AS merchant_label
"""


class ProjectionError(RuntimeError):
    pass


@lru_cache
def driver(uri, username, password):
    return GraphDatabase.driver(
        uri, auth=(username, password), connection_timeout=3, max_transaction_retry_time=3
    )


def transaction_rows(
    db,
    org_id,
    account_ids=None,
    *,
    since=None,
    until=None,
    without=None,
    device_id=None,
    ip_id=None,
    transfer_id=None,
    limit=LIMIT + 1,
):
    source, target = s.accounts.alias("source"), s.accounts.alias("target")
    t, b, d, m = s.transactions, s.beneficiaries, s.devices, s.merchants
    query = (
        select(
            t.c.id.label("tx"),
            t.c.device_id.label("device"),
            d.c.label.label("device_label"),
            t.c.ip_id.label("ip"),
            t.c.merchant_id.label("merchant"),
            m.c.name.label("merchant_label"),
            t.c.occurred_at,
            b.c.id.label("beneficiary"),
            b.c.label.label("beneficiary_label"),
            source.c.id.label("source"),
            source.c.label.label("source_label"),
            source.c.customer_id.label("source_customer"),
            target.c.id.label("target"),
            target.c.label.label("target_label"),
            target.c.customer_id.label("target_customer"),
        )
        .select_from(
            t.join(source, t.c.account_id == source.c.id)
            .join(b, t.c.beneficiary_id == b.c.id)
            .join(target, b.c.account_id == target.c.id)
            .join(d, t.c.device_id == d.c.id)
            .outerjoin(m, t.c.merchant_id == m.c.id)
        )
        .where(t.c.org_id == org_id)
        .order_by(t.c.occurred_at.desc(), t.c.id)
        .limit(limit)
    )
    if account_ids is not None:
        query = query.where(or_(source.c.id.in_(account_ids), target.c.id.in_(account_ids)))
    if since is not None:
        query = query.where(t.c.occurred_at >= since)
    if until is not None:
        query = query.where(t.c.occurred_at <= until)
    if without is not None:
        query = query.where(source.c.id != without, target.c.id != without)
    if device_id is not None:
        query = query.where(t.c.device_id == device_id)
    if ip_id is not None:
        query = query.where(t.c.ip_id == ip_id)
    if transfer_id is not None:
        query = query.where(t.c.id == transfer_id)
    return [
        {
            key: aware(value) if key == "occurred_at" else str(value) if value is not None else None
            for key, value in row.items()
        }
        for row in db.execute(query).mappings()
    ]


def topology(rows, org_id):
    config = settings()
    if not config.neo4j_uri or not rows:
        return rows, "relational-projection"
    graph = driver(config.neo4j_uri, config.neo4j_user, config.neo4j_password)
    payload = [{**row, "occurred_at": row["occurred_at"].isoformat()} for row in rows]
    instants = {row["tx"]: row["occurred_at"] for row in rows}

    def project(tx):
        tx.run(PROJECT, org=str(org_id), rows=payload).consume()
        records = tx.run(READ, org=str(org_id), ids=list(instants)).data()
        if len(records) != len(rows) or {record["tx"] for record in records} != instants.keys():
            raise ProjectionError("Transfer projection did not resolve one path per transfer")
        return [{**record, "occurred_at": instants[record["tx"]]} for record in records]

    with graph.session() as session:
        return session.execute_write(project), "neo4j"


def investigation_topology(rows, org_id):
    config = settings()
    if not rows or not config.neo4j_uri:
        return rows, "relational-projection", 0
    original = {row["tx"]: row for row in rows}
    try:
        with driver(
            config.neo4j_uri, config.neo4j_user, config.neo4j_password
        ).session() as session:
            records = session.execute_read(
                lambda tx: tx.run(READ, org=str(org_id), ids=list(original)).data()
            )
    except (DriverError, Neo4jError):
        return rows, "neo4j-unavailable", 0
    verified = {}
    for record in records:
        source_row = original.get(record["tx"])
        if source_row and all(source_row[key] == value for key, value in record.items()):
            verified[record["tx"]] = {**source_row, **record}
    if len(verified) == len(rows) == len(records):
        return list(verified.values()), "neo4j", len(verified)
    return rows, "neo4j-incomplete", len(verified)


def network(db, org_id, *, since=None):
    rows = transaction_rows(db, org_id, since=since)
    linked, backend = topology(rows[:LIMIT], org_id)
    return analyze(linked, projection=backend, truncated=len(rows) > LIMIT)
