import argparse
import json
from pathlib import Path

from ml.datasets.synthetic import records


def main():
    cli = argparse.ArgumentParser(description="Generate synthetic banking data as JSON Lines")
    cli.add_argument("--customers", type=int, default=240)
    cli.add_argument("--transactions", type=int, default=2400)
    cli.add_argument("--fraud-rate", type=float, default=0.08)
    cli.add_argument("--seed", type=int, default=417)
    cli.add_argument("--output", type=Path, default=Path("ml/datasets/generated/banking.jsonl"))
    options = cli.parse_args()
    if options.customers < 4 or options.transactions < 0 or not 0 <= options.fraud_rate <= 1:
        cli.error("Require at least 4 customers, nonnegative transactions and a rate in [0,1]")
    options.output.parent.mkdir(parents=True, exist_ok=True)
    with options.output.open("w", encoding="utf-8", newline="\n") as output:
        for table, record in records(
            options.customers,
            options.transactions,
            options.fraud_rate,
            options.seed,
        ):
            output.write(json.dumps({"table": table, **record}, default=str) + "\n")
    print(options.output)


if __name__ == "__main__":
    main()
