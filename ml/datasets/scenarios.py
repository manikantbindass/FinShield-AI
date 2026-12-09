from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import batched, islice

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
AUTH_SCENARIOS = frozenset(
    {
        "account takeover",
        "new-device attack",
        "unusual geographic activity",
        "credential compromise",
    }
)
ROWS_PER_CASE = 6
MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Case:
    number: int
    scenario: str
    accounts: tuple[int, int, int, int]
    start: datetime
    amount_minor: int

    def route(self, step):
        hub, *peers = self.accounts
        peer = peers[step % len(peers)]
        match self.scenario:
            case "mule account":
                return (peer, hub) if step < 3 else (hub, peers[-1])
            case "fan-in/fan-out network":
                return (peer, hub) if step < 3 else (hub, peer)
            case "rapid fund transfer":
                return self.accounts[step % 3], self.accounts[step % 3 + 1]
            case "circular money movement":
                return self.accounts[step % 3], self.accounts[(step + 1) % 3]
            case "beneficiary fraud":
                return peer, hub
            case _:
                return hub, peer


def cases_at_positions(rng, customers, transactions, fraud_rate, occurred_at, end):
    count = round(transactions * fraud_rate)
    if count == 0:
        return {}
    positions = sorted(rng.sample(range(transactions), count))
    if count >= ROWS_PER_CASE * len(SCENARIOS):
        batches = batched(positions, ROWS_PER_CASE)
    else:
        # Represent every scenario where the row budget permits, even with short cases.
        case_count = min(count, len(SCENARIOS))
        size, extra = divmod(count, case_count)
        sizes = [size + (case < extra) for case in range(case_count)]
        iterator = iter(positions)
        batches = (tuple(islice(iterator, size)) for size in sizes)

    lookup = {}
    for number, case_positions in enumerate(batches):
        case = Case(
            number=number,
            scenario=SCENARIOS[number % len(SCENARIOS)],
            accounts=tuple(rng.sample(range(customers), 4)),
            start=min(occurred_at(case_positions[0]), end - MINUTE * (len(case_positions) - 1)),
            amount_minor=rng.randint(90_000, 2_000_000),
        )
        lookup.update((position, (case, step)) for step, position in enumerate(case_positions))
    return lookup


def scenario_features(rng, name):
    match name:
        case "mule account" | "fan-in/fan-out network" | "circular money movement":
            return {"network_risk": rng.uniform(0.8, 1)}
        case "rapid fund transfer":
            return {"velocity_ratio": rng.uniform(5, 9)}
        case "transaction velocity anomaly":
            return {"frequency_hour": rng.randint(20, 38), "velocity_ratio": rng.uniform(5, 9)}
        case "account takeover":
            return {"login_anomaly": rng.uniform(0.82, 1), "device_age_days": 0}
        case "new-device attack":
            return {"device_age_days": 0}
        case "beneficiary fraud":
            return {"beneficiary_age_days": rng.randint(0, 2)}
        case "unusual geographic activity":
            return {"location_anomaly": rng.uniform(0.85, 1), "ip_anomaly": rng.uniform(0.7, 1)}
        case "credential compromise":
            return {"login_anomaly": rng.uniform(0.9, 1), "ip_anomaly": rng.uniform(0.7, 1)}
    raise ValueError(f"Unknown synthetic scenario: {name}")
