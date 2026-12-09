from datetime import UTC, datetime, timedelta
from ipaddress import IPv6Address
from random import Random
from uuid import UUID, uuid5

from services.fraud_engine.scoring import FraudFeatures

NAMESPACE = UUID("7482dd1b-c3a1-4e5f-9ec4-61f4457123ad")
SCENARIOS = (
    "mule account",
    "account takeover",
    "rapid fund transfer",
    "transaction velocity anomaly",
    "new-device attack",
    "beneficiary fraud",
    "circular money movement",
    "fan-in/fan-out network",
    "unusual geographic activity",
    "credential compromise",
)
MERCHANTS = (
    "Demo Grocer",
    "Demo Transit Passes",
    "Demo Mobile and Broadband",
    "Demo Pharmacy",
    "Demo Auto Service",
    "Demo Stationery Supply",
    "Demo Fuel Services",
    "Demo Home Utilities",
    "Demo Food Market",
    "Demo Business Software",
    "Demo Medical Supplies",
    "Demo Hardware Outlet",
)


def identity(seed: int, name: str, index: int = 0):
    return uuid5(NAMESPACE, f"{seed}:{name}:{index}")


def records(
    customers: int, transactions: int, fraud_rate: float, seed: int, end: datetime | None = None
):
    if customers < 4 or transactions < 0 or not 0 <= fraud_rate <= 1:
        raise ValueError("Require at least 4 customers, nonnegative transactions and rate in [0,1]")
    rng = Random(seed)
    end = end or datetime(2026, 1, 31, tzinfo=UTC)
    org_id = identity(seed, "org")

    def ix(kind, i):
        return identity(seed, kind, i)

    for i in range(customers):
        yield (
            "customers",
            dict(
                id=ix("customer", i),
                org_id=org_id,
                name=f"Synthetic customer {i}",
                segment=("RETAIL", "SME", "CORPORATE")[i % 3],
            ),
        )
        yield (
            "accounts",
            dict(
                id=ix("account", i),
                org_id=org_id,
                customer_id=ix("customer", i),
                label=f"ACC-{i + 1:06}",
            ),
        )
        yield (
            "beneficiaries",
            dict(
                id=ix("beneficiary", i),
                org_id=org_id,
                account_id=ix("account", i),
                label=f"BEN-{i + 1:06}",
            ),
        )
        yield "devices", dict(id=ix("device", i), org_id=org_id, label=f"DEV-{i + 1:06}")
        yield (
            "ip_addresses",
            dict(
                id=ix("ip", i),
                org_id=org_id,
                address=str(IPv6Address(0x20010DB8000000000000000000000000 + i)),
            ),
        )
    for i, name in enumerate(MERCHANTS):
        yield "merchants", dict(id=ix("merchant", i), org_id=org_id, name=name)

    ordered_positions = sorted(rng.sample(range(transactions), round(transactions * fraud_rate)))
    scenario_by_index = {position: i for i, position in enumerate(ordered_positions)}
    for index in range(transactions):
        fraud_index = scenario_by_index.get(index)
        scenario = (
            SCENARIOS[(fraud_index // 5) % len(SCENARIOS)] if fraud_index is not None else None
        )
        actor, recipient = rng.sample(range(customers), 2)
        device = ip = actor
        occurred = end - timedelta(
            seconds=int((transactions - index) * 86400 * 14 / max(transactions, 1))
        )
        feature = FraudFeatures(
            amount_ratio=round(rng.uniform(0.2, 3.8), 2),
            frequency_hour=rng.randrange(1, 9),
            account_age_days=rng.randrange(15, 1400),
            beneficiary_age_days=rng.randrange(2, 450),
            device_age_days=rng.randrange(2, 800),
            login_anomaly=rng.uniform(0, 0.5),
            ip_anomaly=rng.uniform(0, 0.5),
            time_anomaly=rng.random(),
            location_anomaly=rng.uniform(0, 0.65),
            velocity_ratio=rng.uniform(0.4, 3.1),
            historical_risk=rng.uniform(0, 0.7),
            network_risk=rng.uniform(0, 0.65),
        ).model_dump()
        if scenario:
            k = fraud_index % 5
            pivot = (fraud_index // 5 * 17) % customers
            group = [(pivot + offset) % customers for offset in range(4)]
            if scenario == "circular money movement":
                actor, recipient = group[k % 3], group[(k + 1) % 3]
            elif scenario in {"mule account", "fan-in/fan-out network"}:
                actor, recipient = (
                    (group[0], group[1 + k % 3])
                    if k % 2
                    else (
                        group[1 + k % 3],
                        group[0],
                    )
                )
                device = ip = group[0]
            elif scenario == "rapid fund transfer":
                actor, recipient = group[k % 3], group[k % 3 + 1]
                # Anchor chain events to their group start, spaced a minute apart.
                block_start = (fraud_index // 5) * 5
                anchor = ordered_positions[block_start]
                occurred = end - timedelta(
                    seconds=int((transactions - anchor) * 86400 * 14 / max(transactions, 1))
                    - k * 60
                )
                occurred = min(end, occurred)
            if scenario in {"account takeover", "new-device attack", "credential compromise"}:
                device = (actor + 1) % customers
            if rng.random() < 0.92:
                feature.update(
                    amount_ratio=rng.uniform(3.5, 8.5),
                    frequency_hour=rng.randrange(8, 28),
                    beneficiary_age_days=rng.randrange(0, 10),
                    device_age_days=rng.randrange(0, 10),
                    login_anomaly=rng.uniform(0.52, 1),
                    ip_anomaly=rng.uniform(0.52, 1),
                    location_anomaly=rng.uniform(0.52, 1),
                    velocity_ratio=rng.uniform(3.5, 9),
                    historical_risk=rng.uniform(0.46, 1),
                    network_risk=rng.uniform(0.52, 1),
                )
        elif rng.random() < 0.025:
            feature.update(
                amount_ratio=rng.uniform(3, 6),
                frequency_hour=rng.randrange(5, 17),
                login_anomaly=rng.uniform(0.53, 0.83),
                device_age_days=rng.randint(0, 4),
            )
        merchant = None
        if index % 8 == 0 and not scenario:
            merchant = (index // 8) % len(MERCHANTS)
            if merchant % customers == actor:
                merchant = (merchant + 1) % len(MERCHANTS)
            recipient = merchant % customers
        yield (
            "transactions",
            dict(
                id=ix("transaction", index),
                org_id=org_id,
                account_id=ix("account", actor),
                beneficiary_id=ix("beneficiary", recipient),
                device_id=ix("device", device),
                ip_id=ix("ip", ip),
                merchant_id=ix("merchant", merchant) if merchant is not None else None,
                amount_minor=max(1, round(rng.uniform(2500, 1500000) * feature["amount_ratio"])),
                currency="INR",
                occurred_at=occurred,
                features=feature,
                synthetic_scenario=scenario,
            ),
        )
        if index % 8 == 0 or scenario in {
            "account takeover",
            "new-device attack",
            "unusual geographic activity",
            "credential compromise",
        }:
            yield (
                "cyber_events",
                dict(
                    id=ix("event", index),
                    org_id=org_id,
                    account_id=ix("account", actor),
                    device_id=ix("device", device),
                    ip_id=ix("ip", ip),
                    kind="LOGIN" if index % 3 else "PAYMENT_AUTH",
                    occurred_at=occurred - timedelta(minutes=2),
                    signals=dict(
                        failed_logins=rng.randrange(3) if not scenario else rng.randrange(5, 16),
                        new_device=device != actor,
                        unusual_location=bool(scenario),
                        credential_alert=scenario in {"account takeover", "credential compromise"},
                        privilege_change=scenario == "account takeover",
                        endpoint_signal="HIGH" if scenario == "credential compromise" else "NONE",
                    ),
                ),
            )
