import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

from ml.datasets.synthetic import SCENARIOS, records


def test_direct_export_links_entities_and_is_reproducible(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "generate_data.py"
    output = tmp_path / "banking.jsonl"
    command = [
        sys.executable,
        "-I",
        str(script),
        "--customers",
        "24",
        "--transactions",
        "100",
        "--fraud-rate",
        "0.10",
        "--seed",
        "29",
        "--output",
        str(output),
    ]
    subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    exported = output.read_bytes()
    subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    assert output.read_bytes() == exported
    tables = defaultdict(dict)
    for line in exported.splitlines():
        row = json.loads(line)
        assert row["synthetic"] is True
        assert row["id"] not in tables[row["table"]]
        tables[row["table"]][row["id"]] = row

    assert {
        table: len(tables[table])
        for table in ("customers", "accounts", "devices", "ip_addresses", "beneficiaries")
    } == dict.fromkeys(("customers", "accounts", "devices", "ip_addresses", "beneficiaries"), 24)
    assert len(tables["merchants"]) == 12
    assert (
        len(tables["transactions"])
        == len(tables["login_events"])
        == len(tables["payment_events"])
        == 100
    )
    assert Counter(
        row["scenario"] for row in tables["suspicious_behaviors"].values()
    ) == dict.fromkeys(SCENARIOS, 1)
    assert (
        sum(row["synthetic_scenario"] is not None for row in tables["transactions"].values()) == 10
    )
    assert any(row["merchant_id"] for row in tables["payment_events"].values())
    for payment in tables["payment_events"].values():
        login = tables["login_events"][payment["login_event_id"]]
        transfer = tables["transactions"][payment["transaction_id"]]
        assert login["transaction_id"] == transfer["id"]
        assert login["occurred_at"] < payment["occurred_at"] < transfer["occurred_at"]
        for key in ("account_id", "device_id", "ip_id", "org_id"):
            assert login[key] == payment[key] == transfer[key]
        assert payment["amount_minor"] == transfer["amount_minor"] > 0
        assert transfer["beneficiary_id"] in tables["beneficiaries"]


def test_case_layouts_and_signals_are_observable():
    tables = defaultdict(dict)
    for table, row in records(42, 60, 1, 29, include_export_events=True):
        tables[table][row["id"]] = row
    groups = defaultdict(list)
    for flag in tables["suspicious_behaviors"].values():
        transfer = tables["transactions"][flag["transaction_id"]]
        login = tables["login_events"][flag["login_event_id"]]
        payment = tables["payment_events"][flag["payment_event_id"]]
        recipient = tables["beneficiaries"][transfer["beneficiary_id"]]["account_id"]
        assert flag["scenario"] == transfer["synthetic_scenario"]
        assert payment["transaction_id"] == login["transaction_id"] == transfer["id"]
        groups[flag["scenario"]].append((transfer, recipient, login, flag))

    assert {scenario: len(group) for scenario, group in groups.items()} == dict.fromkeys(
        SCENARIOS, 6
    )
    for group in groups.values():
        assert len({flag["scenario_case_id"] for _, _, _, flag in group}) == 1
        assert [flag["case_step"] for _, _, _, flag in group] == list(range(1, 7))

    mule = groups["mule account"]
    assert len({(row["device_id"], row["ip_id"]) for row, *_ in mule}) == 1
    assert len({row["account_id"] for row, *_ in mule}) == 4
    chain = groups["rapid fund transfer"][:3]
    cycle = groups["circular money movement"][:3]
    for history in (chain, cycle):
        for (first, destination, *_), (second, *_) in pairwise(history):
            assert destination == second["account_id"]
            assert second["occurred_at"] - first["occurred_at"] == timedelta(minutes=1)
    assert chain[0][0]["amount_minor"] > chain[1][0]["amount_minor"] > chain[2][0]["amount_minor"]
    assert cycle[-1][1] == cycle[0][0]["account_id"]

    fan = groups["fan-in/fan-out network"]
    hub = fan[0][1]
    senders = {row["account_id"] for row, target, *_ in fan if target == hub}
    recipients = {target for row, target, *_ in fan if row["account_id"] == hub}
    assert senders == recipients and len(senders) == 3
    velocity = [row for row, *_ in groups["transaction velocity anomaly"]]
    assert len({row["account_id"] for row in velocity}) == 1
    assert velocity[-1]["occurred_at"] - velocity[0]["occurred_at"] == timedelta(seconds=75)
    assert all(row["features"]["frequency_hour"] >= 20 for row in velocity)
    beneficiary = groups["beneficiary fraud"]
    assert len({target for _, target, *_ in beneficiary}) == 1
    assert all(row["features"]["beneficiary_age_days"] <= 2 for row, *_ in beneficiary)

    assert all(
        login["signals"]["privilege_change"] for _, _, login, _ in groups["account takeover"]
    )
    for _, _, login, _ in groups["new-device attack"]:
        assert login["signals"]["new_device"]
        assert not login["signals"]["credential_alert"]
        assert login["observed_region"] == login["home_region"]
    assert all(
        login["observed_region"] != login["home_region"]
        for _, _, login, _ in groups["unusual geographic activity"]
    )
    assert all(
        login["signals"]["credential_alert"] and login["signals"]["failed_logins"] >= 5
        for _, _, login, _ in groups["credential compromise"]
    )
