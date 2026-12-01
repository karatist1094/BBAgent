import argparse
import json
from pathlib import Path

from knowledge.reconciliation import reconcile_file

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reconcile organizer data without a database connection"
    )
    parser.add_argument("--seed", type=Path, default=DATA_DIR / "organizer_synthetic_seed.json")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "reconciliation_report.json")
    args = parser.parse_args()
    print(json.dumps(reconcile_file(args.seed, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
