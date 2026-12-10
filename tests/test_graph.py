from collections import defaultdict
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api import schema_v1 as s
from apps.api.config import settings
from apps.api.db import add, database
from services.graph_engine.patterns import analyze, rapid_chains


def transfers(specs):
    start = datetime(2026, 1, 17, tzinfo=UTC)
    return [
        {
            "tx": f"transfer-{index}",
            "source": source,
            "target": target,
            "source_label": source,
            "target_label": target,
            "device": device,
            "device_label": device,
            "ip": ip,
            "occurred_at": start + timedelta(minutes=offset),
        }
        for index, (source, target, offset, device, ip) in enumerate(specs)
    ]


def test_directed_patterns_preserve_participants_and_transfer_evidence():
    sample = transfers(
        [
            ("A", "B", 0, "phone-A", "ip-A"),
            ("B", "C", 2, "phone-B", "ip-B"),
            ("C", "A", 4, "phone-C", "ip-C"),
            ("D", "A", 20, "shared-phone", "shared-address"),
            ("E", "A", 21, "shared-phone", "shared-address"),
            ("A", "F", 22, "phone-A", "ip-A"),
            ("A", "G", 23, "phone-A", "ip-A"),
            ("A", "G", 40, "phone-A", "ip-A"),
            ("X", "Y", 50, "phone-X", "ip-X"),
            ("Z", "Z", 60, "phone-Z", "ip-Z"),
        ]
    )
    graph = analyze(sample)
    assert graph == analyze(list(reversed(sample)))
    assert graph["components"] == 3
    patterns = defaultdict(list)
    for signal in graph["signals"]:
        patterns[signal["type"]].append(signal)
    assert set(patterns) == {
        "circular transfers",
        "fan-in",
        "fan-out",
        "shared device",
        "shared IP",
        "rapid transfer chains",
        "suspicious community",
    }
    cycle = patterns["circular transfers"][0]
    assert cycle["nodes"] == ["A", "B", "C"]
    assert cycle["transaction_ids"] == ["transfer-0", "transfer-1", "transfer-2"]
    assert patterns["fan-in"][0]["nodes"] == ["A", "C", "D", "E"]
    assert patterns["fan-out"][0]["nodes"] == ["A", "B", "F", "G"]
    assert set(patterns["shared device"][0]["nodes"]) == {"D", "E"}
    assert patterns["shared IP"][0]["entity"]["id"] == "shared-address"
    chain = patterns["rapid transfer chains"][0]
    assert chain["nodes"] == ["A", "B", "C"] and chain["elapsed_seconds"] == 120
    assert chain["transaction_ids"] == ["transfer-0", "transfer-1"]
    accounts = {node["id"]: node for node in graph["nodes"]}
    assert accounts["A"]["centrality"] > accounts["B"]["centrality"] > accounts["Z"]["centrality"]
    assert accounts["A"]["component"] != accounts["X"]["component"]
    assert {edge["count"] for edge in graph["edges"] if edge["target"] == "G"} == {2}


def test_rapid_chain_requires_three_accounts_and_a_strictly_later_second_transfer():
    rows = transfers(
        [
            ("A", "B", 0, "phone-A", "ip-A"),
            ("B", "C", 0, "phone-B", "ip-B"),
            ("B", "A", 2, "phone-B", "ip-B"),
            ("B", "D", 11, "phone-B", "ip-B"),
        ]
    )
    assert list(rapid_chains(rows)) == []


def test_focused_graph_returns_typed_relationships_and_scopes_by_tenant(signed_in):
    client, _, org = signed_in
    overview = client.get("/v1/graph?days=30").json()
    anchor = overview["nodes"][0]
    response = client.get(f"/v1/graph/accounts/{anchor['id']}?days=30")
    assert response.status_code == 200, response.text
    view = response.json()
    assert view["root"] == f"account:{anchor['id']}"
    assert view["projection"] == overview["projection"]
    assert 1 <= view["sample_size"] <= 10
    nodes = {node["id"]: node for node in view["nodes"]}
    relations = defaultdict(set)
    for edge in view["edges"]:
        relations[edge["relation"]].add(
            (nodes[edge["source"]]["type"], nodes[edge["target"]]["type"])
        )
    assert relations["OWNS"] == {("customer", "account")}
    assert relations["SENT"] == {("account", "transaction")}
    assert relations["PAID"] == {("transaction", "beneficiary")}
    assert relations["CREDITS"] == {("beneficiary", "account")}
    assert relations["USED"] == {("account", "device")}
    assert relations["CONNECTED_FROM"] == {("account", "ip_address")}
    assert all(
        node["label"].startswith("IP ") for node in nodes.values() if node["type"] == "ip_address"
    )
    assert client.get("/v1/graph?days=91").status_code == 422
    for kind, query_key, relation in (
        ("shared device", "device_id", "USED"),
        ("shared IP", "ip_id", "CONNECTED_FROM"),
    ):
        signal = next(item for item in overview["signals"] if item["type"] == kind)
        scoped = client.get(
            f"/v1/graph/accounts/{signal['anchor']}", params={query_key: signal["entity"]["id"]}
        )
        assert scoped.status_code == 200, scoped.text
        links = [edge for edge in scoped.json()["edges"] if edge["relation"] == relation]
        assert len({edge["source"] for edge in links}) >= 2
        assert len({edge["target"] for edge in links}) == 1
    assert client.get(f"/v1/graph/accounts/{anchor['id']}?device_id={uuid4()}").status_code == 404

    with Session(database(settings().database_url)) as db, db.begin():
        isolated_owner = db.scalar(
            select(s.customers.c.id).where(s.customers.c.org_id == org).limit(1)
        )
        isolated = add(db, s.accounts, org_id=org, customer_id=isolated_owner, label="ISOLATED")
        foreign_org = add(db, s.organizations, name=f"Fixture {uuid4()}")
        foreign_customer = add(
            db, s.customers, org_id=foreign_org, name="Synthetic", segment="RETAIL"
        )
        foreign_account = add(
            db, s.accounts, org_id=foreign_org, customer_id=foreign_customer, label="FOREIGN"
        )
    assert client.get(f"/v1/graph/accounts/{foreign_account}").status_code == 404
    isolated_view = client.get(f"/v1/graph/accounts/{isolated}").json()
    assert isolated_view["sample_size"] == 0
    assert {node["type"] for node in isolated_view["nodes"]} == {"account", "customer"}
