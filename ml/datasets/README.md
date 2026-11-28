# Synthetic banking data

The generator uses a seeded pseudorandom number source and UUIDv5 identifiers derived from the seed, entity type, and row number. Customer, merchant, and account labels are generated, and network telemetry uses the documentation IPv6 block. Amounts are synthetic INR minor units. Rows span 14 synthetic days. The CLI uses a fixed end date for reproducibility and the workspace seed uses the initialization date.

The requested scenario rate selects a fixed number of transaction positions. Scenarios are assigned in small groups to create linked motifs, including circular transfers, accounts sharing devices and addresses, fast chains, and fan-in or fan-out. Other groups perturb fraud features and generate related authentication or payment telemetry. Low-signal fraud and high-signal legitimate rows create overlap. Feature definitions approximate banking behavior for testing. The generator does not reproduce actual event distributions or a bank's feature system.

JSONL output streams typed records for customers, accounts, beneficiaries, devices, network addresses, merchants, transfers, and security events. Set larger sample counts when you want all ten scenarios represented.
