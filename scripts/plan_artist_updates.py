"""Read validated registry and a prior manifest; emit a plan without committing state."""
import argparse
import json
from pathlib import Path
from collectors.registry import load_bundles
from collectors.artist_incremental import plan

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args()
    if args.previous.exists():
        previous = json.loads(args.previous.read_text(encoding="utf-8"))
    elif args.bootstrap:
        previous = {}
    else:
        parser.error("Previous manifest missing; use --bootstrap only for a new store")
    bundles, shared, taxonomy, settings = load_bundles()
    result = plan(previous, bundles)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temp = args.output.with_suffix(args.output.suffix + ".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(args.output)

if __name__ == "__main__":
    main()
