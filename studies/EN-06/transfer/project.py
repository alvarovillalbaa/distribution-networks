"""Extract a portable, pinned cross-repository allocation and evidence sample."""

import hashlib
import json
from pathlib import Path

here = Path(__file__).resolve().parent
producer = here.parents[3] / "energy-orchestration/studies/EN-03"
plan = json.loads((here / "protocol.json").read_bytes())
pins = plan["producer_sha256"]
sources = {}
for name, expected in pins.items():
    path = producer / name
    raw = path.read_bytes()
    if path.resolve() != path or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("unrecognized EN-03 input")
    sources[name] = json.loads(raw)
result, definition = sources["allocation/result.json"], sources["allocation/protocol.json"]
if definition["study"] != result["study"] or len(result["grid"]) != 40:
    raise ValueError("wrong allocation source")
arms = (result["selected"], plan["reference"])
source = {"producer": result["study"], "selected": result["selected"], "hashes": pins,
          "anchors": {k: result["grid"][k]["windows"] for k in arms}, "cases": result["window_order"],
          "profiles": sources["offers.json"], "model": sources["protocol.json"]}
output = (json.dumps(source, indent=2, allow_nan=False) + "\n").encode()
target = here / "source.json"
if target.exists():
    if output != target.read_bytes():
        raise ValueError("transfer payload changed")
else:
    with target.open("xb") as stream:
        stream.write(output)
