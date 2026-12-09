from datetime import UTC, datetime, timedelta
from ipaddress import IPv6Address
from random import Random
from uuid import UUID, uuid5

from ml.datasets.scenarios import AUTH_SCENARIOS, cases_at_positions, scenario_features
from ml.datasets.scenarios import SCENARIOS as SCENARIOS

NAMESPACE = UUID("7482dd1b-c3a1-4e5f-9ec4-61f4457123ad")
DEFAULT_END = datetime(2026, 1, 31, tzinfo=UTC)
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
REGIONS = ("DEMO-NORTH", "DEMO-EAST", "DEMO-SOUTH", "DEMO-WEST")


def identity(seed: int, name: str, index: int = 0):
    return uuid5(NAMESPACE, f"{seed}:{name}:{index}")


def baseline_features(rng):
    return {
        "amount_ratio": round(rng.uniform(0.2, 3.8), 2),
        "frequency_hour": rng.randrange(1, 9),
        "account_age_days": rng.randrange(15, 1400),
        "beneficiary_age_days": rng.randrange(2, 450),
        "device_age_days": rng.randrange(2, 800),
        "login_anomaly": rng.uniform(0, 0.5),
        "ip_anomaly": rng.uniform(0, 0.5),
        "time_anomaly": rng.random(),
        "location_anomaly": rng.uniform(0, 0.65),
        "velocity_ratio": rng.uniform(0.4, 3.1),
        "historical_risk": rng.uniform(0, 0.7),
        "network_risk": rng.uniform(0, 0.65),
    }


def login_signals(rng, scenario, actor, device, address):
    credential_alert = scenario in {"account takeover", "credential compromise"}
    return dict(
        failed_logins=rng.randrange(5, 16) if credential_alert else rng.randrange(3),
        new_device=device != actor,
        unusual_location=REGIONS[actor % len(REGIONS)] != REGIONS[address % len(REGIONS)],
        credential_alert=credential_alert,
        privilege_change=scenario == "account takeover",
        endpoint_signal="HIGH" if scenario == "credential compromise" else "NONE",
    )


def records(
    customers: int,
    transactions: int,
    fraud_rate: float,
    seed: int,
    end: datetime | None = None,
    *,
    include_export_events: bool = False,
):
    if customers < 4 or transactions < 0 or not 0 <= fraud_rate <= 1:
        raise ValueError("Require at least 4 customers, nonnegative transactions and rate in [0,1]")
    end = end or DEFAULT_END
    if end.utcoffset() is None:
        raise ValueError("The end time must include a time zone")
    end = end.astimezone(UTC)
    start = end - timedelta(days=14) + timedelta(minutes=2)
    interval = (end - start) / max(transactions, 1)
    rng = Random(seed)
    org_id = identity(seed, "org")

    def ix(kind, i):
        return identity(seed, kind, i)

    def occurred_at(index):
        return start + index * interval

    for i in range(customers):
        yield (
            "customers",
            dict(
                id=ix("customer", i),
                org_id=org_id,
                name=f"Synthetic customer {i + 1:06}",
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

    cases = cases_at_positions(rng, customers, transactions, fraud_rate, occurred_at, end)
    for index in range(transactions):
        case, step = cases.get(index, (None, 0))
        scenario = case.scenario if case else None
        actor, recipient = case.route(step) if case else rng.sample(range(customers), 2)
        device = address = actor
        occurred = occurred_at(index)
        features = baseline_features(rng)
        indicators = {}
        if case:
            occurred = case.start + timedelta(
                seconds=(15 if scenario == "transaction velocity anomaly" else 60) * step
            )
            alternate = actor - 1 if actor else 1
            if scenario in {"account takeover", "new-device attack"}:
                device = alternate
            if scenario in {
                "account takeover",
                "unusual geographic activity",
                "credential compromise",
            }:
                address = alternate
            if scenario == "mule account":
                device = address = case.accounts[0]
            # A shared stress profile produces strong signals, while some cases stay subtle.
            if rng.random() < 0.9:
                features.update(
                    amount_ratio=rng.uniform(3.5, 8.5),
                    frequency_hour=rng.randrange(8, 28),
                    login_anomaly=rng.uniform(0.52, 1),
                    ip_anomaly=rng.uniform(0.52, 1),
                    time_anomaly=rng.uniform(0.65, 1),
                    location_anomaly=rng.uniform(0.52, 1),
                    velocity_ratio=rng.uniform(3.5, 9),
                    historical_risk=rng.uniform(0.46, 1),
                    network_risk=rng.uniform(0.52, 1),
                )
            indicators = scenario_features(rng, scenario)
            features.update(indicators)
        elif rng.random() < 0.025:
            features.update(
                amount_ratio=rng.uniform(3, 6),
                frequency_hour=rng.randrange(5, 17),
                login_anomaly=rng.uniform(0.53, 0.83),
                device_age_days=rng.randint(0, 4),
            )

        merchant = None
        if index % 8 == 0 and not case:
            merchant = (index // 8) % len(MERCHANTS)
            if merchant % customers == actor:
                merchant = (merchant + 1) % len(MERCHANTS)
            recipient = merchant % customers
        amount = max(1, round(rng.lognormvariate(11.2, 1) * features["amount_ratio"]))
        if case and scenario == "rapid fund transfer":
            amount = round(case.amount_minor * (1 - (step % 3) * 0.07))

        context = dict(
            org_id=org_id,
            account_id=ix("account", actor),
            device_id=ix("device", device),
            ip_id=ix("ip", address),
        )
        transfer = dict(
            id=ix("transaction", index),
            **context,
            beneficiary_id=ix("beneficiary", recipient),
            merchant_id=ix("merchant", merchant) if merchant is not None else None,
            amount_minor=amount,
            currency="INR",
            occurred_at=occurred,
            features=features,
            synthetic_scenario=scenario,
        )
        yield "transactions", transfer

        login_time = occurred - timedelta(seconds=60)
        payment_time = occurred - timedelta(seconds=5)
        signals = login_signals(rng, scenario, actor, device, address)
        if index % 8 == 0 or scenario in AUTH_SCENARIOS:
            is_payment = scenario not in AUTH_SCENARIOS and index % 3 == 0
            yield (
                "cyber_events",
                dict(
                    id=ix("event", index),
                    **context,
                    kind="PAYMENT_AUTH" if is_payment else "LOGIN",
                    occurred_at=payment_time if is_payment else login_time,
                    signals=signals,
                ),
            )
        if not include_export_events:
            continue

        login_id, payment_id = ix("login-event", index), ix("payment-event", index)
        yield (
            "login_events",
            dict(
                id=login_id,
                **context,
                transaction_id=transfer["id"],
                occurred_at=login_time,
                outcome="SUCCESS",
                home_region=REGIONS[actor % len(REGIONS)],
                observed_region=REGIONS[address % len(REGIONS)],
                signals=signals,
            ),
        )
        yield (
            "payment_events",
            dict(
                id=payment_id,
                **context,
                transaction_id=transfer["id"],
                login_event_id=login_id,
                occurred_at=payment_time,
                beneficiary_id=transfer["beneficiary_id"],
                merchant_id=transfer["merchant_id"],
                channel="MERCHANT_PAYMENT" if merchant is not None else "TRANSFER",
                authorization="STEP_UP"
                if signals["new_device"] or signals["unusual_location"]
                else "STANDARD",
                outcome="AUTHORIZED",
                amount_minor=amount,
                currency="INR",
            ),
        )
        if case:
            yield (
                "suspicious_behaviors",
                dict(
                    id=ix("suspicious-behavior", index),
                    **context,
                    transaction_id=transfer["id"],
                    login_event_id=login_id,
                    payment_event_id=payment_id,
                    occurred_at=occurred,
                    scenario=scenario,
                    scenario_case_id=ix("scenario-case", case.number),
                    case_step=step + 1,
                    indicators=indicators,
                ),
            )
