"""Replay EN-06 with stable treatment of dispatch roundoff at the AC target."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARENT = HERE.parent


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def create(name, data):
    with (HERE / name).open("xb") as stream:
        stream.write(data)


def inputs(plan):
    freeze = PARENT / "freeze.json"
    require(digest(freeze) == plan["parent_freeze_sha256"], "parent freeze changed")
    for path, expected in json.loads(freeze.read_bytes()).items():
        require(digest(PARENT / path) == expected, f"parent input changed: {path}")
    require(digest(PARENT / "result.json") == plan["parent_result_sha256"], "parent result changed")
    return encode({f: digest(HERE / f) for f in ("run.py", "protocol.json")})


def experiment(plan):
    # Load a private copy so the archived runner and its AC solver stay intact.
    spec = importlib.util.spec_from_file_location("transfer_101", PARENT / "run.py")
    parent = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parent)
    protocol = json.loads((PARENT / "protocol.json").read_bytes())
    original = json.loads((PARENT / "result.json").read_bytes())
    require(original["study"] == protocol["study"] == plan["parent"], "parent study")

    class FeederBank(parent.FeederBank):
        def apply(self, load, available, clear):
            required = clear[0]
            if required - available <= plan["comparison_ulps"] * math.ulp(required):
                return clear
            return super().apply(load, available, clear)

    bank = FeederBank(protocol["nodes"])
    load = 3.0
    clear = bank.exchange(load)
    require(clear[1] < load, "test requires a constrained path")
    require(bank.apply(load, math.nextafter(clear[0], 0.), clear) == clear, "roundoff fallback")
    shortage = bank.apply(load, clear[0] - 1e-6, clear)
    require(shortage[0] <= clear[0] - 1e-6 + 1e-11 and shortage[1] < clear[1], "real deficit ignored")

    parent.FeederBank = FeederBank
    result = parent.experiment(protocol)
    for key in ("scenario_order", "weather_sha256", "source_anchor_rows"):
        require(result[key] == original[key], f"cohort changed: {key}")
    require(result["cases"].keys() == original["cases"].keys(), "dispatch arms changed")
    for name, case in result["cases"].items():
        baseline = original["cases"][name]["rows"]
        for old, new in zip(baseline, case["rows"], strict=True):
            require(old.split(",")[:3] == new.split(",")[:3], f"service or diversity changed: {name}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for action in ("seal", "capture", "verify"):
        modes.add_argument("--" + action, action="store_true")
    args = parser.parse_args()
    plan = json.loads((HERE / "protocol.json").read_bytes())
    hashes = inputs(plan)
    if args.seal:
        create("freeze.json", hashes)
        return
    require(hashes == (HERE / "freeze.json").read_bytes(), "successor input changed")
    mark = {"study": plan["study"], "freeze_sha256": digest(HERE / "freeze.json")}
    if args.capture:
        create("first-attempt.json", encode(mark))
    require((HERE / "first-attempt.json").read_bytes() == encode(mark), "wrong attempt")
    result = encode(mark | experiment(plan))
    if args.capture:
        create("result.json", result)
    require((HERE / "result.json").read_bytes() == result, "replay mismatch")
    print(mark["study"], "PASS", digest(HERE / "result.json"))


if __name__ == "__main__":
    main()
