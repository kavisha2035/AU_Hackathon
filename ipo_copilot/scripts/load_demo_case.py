"""Copy a prebuilt case state into data/cases/demo so a demo starts with extraction, policy and outputs already done.

    python scripts/load_demo_case.py [--from DIR] [--force]

DIR defaults to benchmark/uc2_pack/demo_state (or $IPO_DEMO_STATE): a case folder produced by an earlier run (it holds
state.json, registry/ and v1/...). That folder contains the bank's redacted internal data, so it is NOT committed;
data/ is git-ignored too. Build it once by running the pack (python -m app.benchmark.run ... or the UI) and copying that case folder."""
from __future__ import annotations
import argparse, os, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--from", dest="src", type=Path, default=Path(os.environ.get("IPO_DEMO_STATE", ROOT / "benchmark/uc2_pack/demo_state")))
    ap.add_argument("--force", action="store_true", help="replace an existing data/cases/demo")
    a = ap.parse_args(argv)
    dst = ROOT / "data" / "cases" / "demo"
    if not (a.src / "state.json").exists():
        print(f"error: {a.src} has no state.json; point --from at a saved case folder", file=sys.stderr)
        return 2
    if dst.exists():
        if not a.force:
            print(f"error: {dst} already exists (use --force to replace it)", file=sys.stderr)
            return 1
        shutil.rmtree(dst)
    shutil.copytree(a.src, dst)
    print(f"demo case copied to {dst}; start the API and open case 'demo'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
