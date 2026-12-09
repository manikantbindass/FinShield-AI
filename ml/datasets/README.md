# Synthetic Banking Data Generator

Run from the repository root with Python 3.12 or later. The generator uses the Python standard library and accepts no source dataset.

```bash
python scripts/generate_data.py \
  --customers 10000 \
  --transactions 100000 \
  --fraud-rate 0.02
```

The default output is `ml/datasets/generated/banking.jsonl`. Use `--output PATH` to choose a different location and `--seed INTEGER` to generate a different repeatable dataset. The defaults are 240 customers, 2,400 transactions, a fraud rate of 0.08, and seed 417. The minimum is four customers, and both zero transactions and zero fraud are supported. The generator replaces the output file after the complete export is written.

## Output

Each JSON Lines record has a `table`, a UUID `id`, an `org_id`, and `synthetic: true`. UUID references link the entities within the same export. Event timestamps use ISO 8601 UTC and amounts use positive INR minor units.

| `table` | What the export contains |
| --- | --- |
| `customers`, `accounts`, `beneficiaries` | A generated label, one source account, and one destination beneficiary per customer, with retail, SME, and corporate customer segments. |
| `devices`, `ip_addresses` | One default device and documentation-range IPv6 address per account. Scenarios can reuse these entities across accounts. |
| `merchants` | Twelve fictional merchants with consistent settlement destinations in the generated beneficiary population. |
| `transactions` | Account and beneficiary references, device, IP address, amount, optional merchant, risk features, and nullable `synthetic_scenario`. |
| `login_events` | A login observation per transaction with a synthetic home and observed region, outcome, and signals such as prior failures and unfamiliar devices. |
| `payment_events` | A payment authorization per transaction linked to the login, beneficiary, amount, and payment channel. |
| `cyber_events` | A sampled login or payment authorization record in the database seed format. |
| `suspicious_behaviors` | One row per labeled transaction with its scenario, case UUID, position in the case, related event IDs, and scenario-specific indicators. |

## Methodology

1. A seeded pseudorandom generator selects actors, counterparties, amounts, and feature values. UUIDv5 identifiers derive from the seed, entity type, and row number. Customer and merchant labels, regions, and addresses are generated internally. The generator uses no input files, customer records, or online sources. IP addresses come from `2001:db8::/32`.
2. Background transaction times are spread across 14 days. The CLI anchors the window to January 31, 2026, and the database seeder anchors it to initialization time. Amounts have a long-tailed synthetic distribution. The generator reuses account, device, IP, and merchant settlement references across events.
3. Exactly `round(transactions * fraud_rate)` transaction positions receive scenario labels. A seeded sample selects the positions. Cases group the labeled rows in sets of up to six and cycle through the ten scenarios. With at least ten labeled transactions, every scenario appears. Small exports can contain abbreviated cases, and 60 or more labels provide a full example of each pattern.
4. Scenario cases assign shared participants, event timing, and targeted signals. Most labeled transactions also receive elevated background features. Some labeled rows have weaker signals, and a small portion of unlabeled rows have anomalous features. Use `synthetic_scenario` and `suspicious_behaviors` as ground truth.

| Scenario | Observable change |
| --- | --- |
| Mule account | Several senders pay one account and share a device and IP address. A later transfer passes funds onward. |
| Account takeover | A single account uses an unfamiliar device and IP address alongside authentication and privilege-change signals. |
| Rapid fund transfer | Consecutive hops forward decreasing amounts at one-minute intervals. |
| Transaction velocity anomaly | One account sends to several recipients at 15-second intervals with elevated frequency and velocity features. |
| New-device attack | The source uses an unfamiliar device from its usual synthetic region. |
| Beneficiary fraud | Several senders pay the same recently established beneficiary. |
| Circular money movement | Three account-to-account transfers close a directed loop. |
| Fan-in/fan-out network | Three peers send to a hub, then the hub sends to three peers. |
| Unusual geographic activity | A login uses an IP assigned to a different synthetic region and carries elevated location and IP features. |
| Credential compromise | Authentication telemetry shows repeated failures and credential and endpoint alerts. |

Rows stream in entity and transaction order. Sort event records by `occurred_at` for time-series analysis. Keep the same `scenario_case_id` in a single split when evaluating models so related transactions stay together. Hold out a different seed for independent synthetic evaluation. Use these fixtures to test selected patterns and measure how a model responds to synthetic events.
