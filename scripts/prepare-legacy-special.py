"""Read/hash-check only the 22 special chunks; writes a private portable package."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from services.legacy_special_migration import load_legacy_package

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
package = load_legacy_package(args.source)
args.output.parent.mkdir(parents=True, exist_ok=True)
if args.output.exists():
    if json.loads(args.output.read_bytes()) != package:
        raise SystemExit('Existing source package differs; choose a new output path')
else:
    args.output.write_text(json.dumps(package, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps({'chunks': len(package['chunks']), 'source_hash': package['source_hash']}))
