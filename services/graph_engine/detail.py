from itertools import islice
from uuid import UUID

from services.graph_engine.graph import (
    DIRECT_LIMIT,
    LIMIT,
    NEARBY_LIMIT,
    topology,
    transaction_rows,
)


def nearby_transfers(db, org_id, account_id, since):
    direct = transaction_rows(db, org_id, [account_id], since=since, limit=DIRECT_LIMIT + 1)
    roots = direct[:DIRECT_LIMIT]
    neighbors = {UUID(row[key]) for row in roots for key in ("source", "target")} - {account_id}
    nearby = (
        transaction_rows(
            db, org_id, sorted(neighbors), since=since, without=account_id, limit=NEARBY_LIMIT + 1
        )
        if neighbors
        else []
    )
    return [*roots, *nearby[:NEARBY_LIMIT]], len(direct) > DIRECT_LIMIT or len(
        nearby
    ) > NEARBY_LIMIT


def shared_transfers(db, org_id, account_id, since, *, device_id, ip_id):
    observations = transaction_rows(db, org_id, since=since, device_id=device_id, ip_id=ip_id)
    source_samples = {}
    for row in observations[:LIMIT]:
        source_samples.setdefault(row["source"], row)
    anchor = source_samples.pop(str(account_id), None)
    if anchor is None:
        return [], False
    limit = DIRECT_LIMIT + NEARBY_LIMIT - 1
    return [anchor, *islice(source_samples.values(), limit)], len(observations) > LIMIT or len(
        source_samples
    ) > limit


def account_network(db, org_id, account, *, since=None, device_id=None, ip_id=None):
    if device_id is not None or ip_id is not None:
        rows, truncated = shared_transfers(
            db, org_id, account["id"], since, device_id=device_id, ip_id=ip_id
        )
        if not rows:
            return None
    else:
        rows, truncated = nearby_transfers(db, org_id, account["id"], since)
    related, backend = topology(rows, org_id)
    return {
        "projection": backend,
        "sample_size": len(related),
        "truncated": truncated,
        **entities(related, account),
    }


def entities(rows, account):
    nodes = {}
    links = {}

    def node(kind, reference, label, **details):
        identifier = f"{kind}:{reference}"
        nodes[identifier] = {
            "id": identifier,
            "type": kind,
            "reference": reference,
            "label": label,
            **details,
        }
        return identifier

    def link(source, target, relation):
        identifier = f"{source}/{relation}/{target}"
        links[identifier] = {
            "id": identifier,
            "source": source,
            "target": target,
            "relation": relation,
        }

    def customer(reference):
        return node("customer", reference, f"Customer {reference[:8]}")

    root = node("account", str(account["id"]), account["label"])
    link(customer(str(account["customer_id"])), root, "OWNS")
    for row in rows:
        source = node("account", row["source"], row["source_label"])
        target = node("account", row["target"], row["target_label"])
        transfer = node(
            "transaction", row["tx"], f"Transfer {row['tx'][:8]}", occurred_at=row["occurred_at"]
        )
        beneficiary = node("beneficiary", row["beneficiary"], row["beneficiary_label"])
        device = node("device", row["device"], row["device_label"])
        address = node("ip_address", row["ip"], f"IP {row['ip'][:8]}")
        link(customer(row["source_customer"]), source, "OWNS")
        link(customer(row["target_customer"]), target, "OWNS")
        link(source, transfer, "SENT")
        link(transfer, beneficiary, "PAID")
        link(beneficiary, target, "CREDITS")
        link(source, device, "USED")
        link(source, address, "CONNECTED_FROM")
        if row["merchant"] is not None:
            merchant = node("merchant", row["merchant"], row["merchant_label"])
            link(source, merchant, "SHOPS_AT")
    return {"root": root, "nodes": list(nodes.values()), "edges": list(links.values())}
