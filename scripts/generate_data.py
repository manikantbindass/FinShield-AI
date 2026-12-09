import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID


def json_value(value):
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def write_dataset(destination, rows):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=destination.parent,
            prefix=f".{destination.name}.",
            suffix=".tmp",
            delete=False,
        ) as output:
            temporary = Path(output.name)
            for table, record in rows:
                output.write(
                    json.dumps(
                        {"table": table, "synthetic": True, **record},
                        default=json_value,
                        separators=(",", ":"),
                        allow_nan=False,
                    )
                    + "\n"
                )
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(
        description="Generate linked synthetic banking data as JSON Lines"
    )
    cli.add_argument("--customers", type=int, default=240)
    cli.add_argument("--transactions", type=int, default=2400)
    cli.add_argument("--fraud-rate", type=float, default=0.08)
    cli.add_argument("--seed", type=int, default=417)
    cli.add_argument("--output", type=Path, default=Path("ml/datasets/generated/banking.jsonl"))
    options = cli.parse_args()
    if options.customers < 4 or options.transactions < 0 or not 0 <= options.fraud_rate <= 1:
        cli.error("Require at least 4 customers, nonnegative transactions and a rate in [0,1]")
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ml.datasets.synthetic import records

    write_dataset(
        options.output,
        records(
            options.customers,
            options.transactions,
            options.fraud_rate,
            options.seed,
            include_export_events=True,
        ),
    )
    print(options.output)


if __name__ == "__main__":
    main()
