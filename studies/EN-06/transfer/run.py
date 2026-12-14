"""Transfer a source allocation selected in EN-03 to an AC-constrained EN-06 network."""

import argparse
import hashlib
import json
from pathlib import Path

from collections import Counter
from functools import lru_cache
import importlib.util
from math import sin, pi
from random import Random
from statistics import mean


def new_weather(seed):
    rng = Random(seed)
    water = rng.uniform(.26, .95)
    thermal = rng.uniform(.58, .98)
    tape = []
    for _ in range(16):
        shared = rng.random()
        sun = .12 + .56 * shared + .4 * rng.random()
        wind = .08 + .48 * shared + .5 * rng.random()
        tape.extend([(sun, wind, water, thermal)] * 3)
    return tape


def fixed(t, weather):
    sun, wind, water, thermal = weather
    cosine = max(0, sin((t % 24 - 6) * pi / 12))
    return {"pv": min(1., cosine * sun), "csp": min(1., cosine**1.5 * sun),
            "onshore": wind * (.45 + .32 * sin(.56 * t)),
            "offshore": wind * (.58 + .25 * sin(.29 * t + .5)), "run_river": .65 * water,
            "geothermal": .86, "nuclear": .92 * (thermal if 14 <= t < 28 else 1),
            "wave": .36 + .15 * sin(.49 * t), "tidal": .75 * abs(sin(2 * pi * t / 12.42))}


class FeederBank:
    def __init__(self, nodes):
        self.n = nodes
        self.parent = json.loads((HERE.parent / "protocol.json").read_bytes())
        spec = importlib.util.spec_from_file_location("ac_model", HERE.parent / "run.py")
        ac = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ac)
        self.solve = ac.resolve
        length = self.parent["max_feeder_length"]
        self.paths = Counter(min(length, nodes-i) for i in range(0, nodes, length))
        require(sum(size * count for size, count in self.paths.items()) == nodes, "path coverage")

    @lru_cache(maxsize=16384)
    def exchange(self, target):
        supplied = served = dissipated = 0.
        for size, repeat in self.paths.items():
            gradient = [target * (1 + .4 * (i - (size-1)/2) / max(1, size-1)) for i in range(size)]
            fraction, imports, heat, _ = self.solve(gradient, False, self.parent)
            supplied += repeat * imports
            served += repeat * fraction * sum(gradient)
            dissipated += repeat * heat
        require(abs(supplied - served - dissipated) < 1e-7, "feeder-bank power balance")
        return tuple(v / self.n for v in (supplied, served, dissipated))

    def apply(self, load, available, clear):
        if available >= clear[0]:
            return clear
        # The all-feeder same-fraction fallback is conservative. Re-solve the
        # AC network after scaling. Do not credit the reduction in line heat.
        request = clear[1] * available / clear[0]
        if len(self.paths) > 1:
            # One partial path can have a different capacity fraction.
            request = min(request, load * available / clear[0])
        outcome = self.exchange(request)
        if outcome[0] <= available + 1e-11:
            return outcome
        low, high = 0., request
        for _ in range(16):
            mid = (low + high) / 2
            if self.exchange(mid)[0] <= available:
                low = mid
            else:
                high = mid
        return self.exchange(low)


def replay(source, feeder, label, thermal, tape, mode):
    p = source["model"]
    split, steady, flex = label.split("/")
    rules = p["flexible_order_and_limits"]
    weights = {k: float(flex) if k in rules else float(steady) if k in ("geothermal", "nuclear") else 1
               for k in p["portfolios"]["broad"]}
    capacity = {k: w * p["capacity_kW"] / sum(weights.values()) for k, w in weights.items()}
    budget = {k: capacity[k] * r[1] * (tape[0][2] if k == "reservoir" else 1) for k, r in rules.items()}
    last, stock, delivery = Counter(), Counter(), Counter()
    charge_eta, output_eta = p["storage_charge_discharge_eta"]["lithium_ion"]
    power = p["storage_kW"]
    totals = Counter()
    for t, heat in enumerate(thermal):
        load = heat + .68 + .68 * (17 <= t % 24 < 21)
        clear = (load, load, 0.) if mode == "bus" else feeder.exchange(load)
        target = clear[0] if mode == "coupled" else load
        supply = {k: capacity[k] * v for k, v in fixed(t, tape[t]).items()}
        inventory = stock.total()
        forced = max(0., inventory * output_eta - power * (47-t))
        residual = max(0., target - sum(supply.values()) - forced)
        offers = {k: min(budget[k], capacity[k], last[k] + capacity[k] * rules[k][0]) for k in rules}
        ratio = min(1., residual / sum(offers.values())) if sum(offers.values()) else 0
        for k, potential in offers.items():
            amount = min(residual, potential) if split == "priority" else ratio * potential
            last[k] = supply[k] = amount
            budget[k] -= amount
            residual = max(0., residual - amount)
        generated = sum(supply.values())
        out = max(forced, min(power, inventory * output_eta, max(0., target - generated)))
        room = min(p["storage_kWh"], power * (47-t) / output_eta) - inventory
        incoming = 0. if out else min(power, max(0., room / charge_eta), max(0., generated-target))
        available = generated - incoming + out
        if mode == "bus":
            used = served = min(available, load)
            wire = 0.
        else:
            used, served, wire = feeder.apply(load, available, clear)
        require(used <= available + 1e-10 and served <= clear[1] + 1e-9, "no free grid import")
        for k, amount in supply.items():
            released = stock[k] * out / inventory if inventory > 1e-12 else 0.
            stored = amount * incoming / generated
            stock[k] += stored * charge_eta - released / output_eta
            delivery[k] += (amount + released - stored) * served / available
        require(min(stock.values()) > -1e-9 and stock.total() <= p["storage_kWh"] + 1e-9, "state")
        totals.update({"generation": generated, "request": load, "served": served, "wire": wire,
                       "conversion": incoming * (1-charge_eta) + out * (1/output_eta - 1),
                       "spill": max(0., available - used), "unmet": max(0., load-served),
                       "network_floor": max(0., load-clear[1])})
    size = 1 if mode == "bus" else feeder.n
    residual = totals["generation"] - totals["served"] - totals["wire"] - totals["conversion"] - totals["spill"]
    require(abs(residual) * size < 1e-5 and abs(stock.total()) * size < 1e-5, "closed energy ledger")
    require(abs(delivery.total() - totals["served"]) * size < 1e-5, "source attribution")
    families = Counter()
    for k, value in delivery.items():
        families[p["families"][k]] += value
    counts = [sum(x >= delivery.total() * .01 for x in group.values()) for group in (delivery, families)]
    return [totals["unmet"] * feeder.n < 1e-5, *counts, *(round(totals[k], 6) for k in
            ("unmet", "spill", "conversion", "wire", "network_floor", "generation", "request"))]


def experiment(plan):
    src = json.loads((HERE / "source.json").read_bytes())
    require(src["hashes"] == plan["producer_sha256"], "producer pins")
    bank = FeederBank(plan["nodes"])
    cases = src["cases"]
    profiles = src["profiles"]
    # Recover the producer's service and diversity evidence before scoring new conditions.
    for label, rows in src["anchors"].items():
        require(len(cases) == len(rows) == 18, "anchor coverage")
        for name, row in zip(cases, rows):
            case, offer, weather = name.split("/")
            result = replay(src, bank, label, profiles[case][offer], [src["model"]["weather"][weather]] * 48, "bus")
            require(result[:6] == row, "producer baseline mismatch")
    tapes = {s: new_weather(s) for s in plan["new_weather_seeds"]}
    require(len(set(map(tuple, tapes.values()))) == len(tapes) == 8, "weather collision")
    old = set(map(tuple, src["model"]["weather"].values()))
    require(all(old.isdisjoint(tape) for tape in tapes.values()), "source overlap")
    runs = {f"{s}/{case}/{arm}": (tape, heat) for s, tape in tapes.items()
            for case, arms in profiles.items() for arm, heat in arms.items()}
    require(len(runs) == 48, "registered cohort")
    ledger = {}
    for mode in plan["modes"]:
        for label in (plan["reference"], src["selected"]):
            rows = [replay(src, bank, label, heat, tape, mode) for tape, heat in runs.values()]
            ledger[f"{mode}/{label}"] = {
                "complete": sum(r[0] for r in rows),
                "complete_ten_families": sum(r[0] and r[2] == 10 for r in rows),
                "complete_fourteen_technologies": sum(r[0] and r[1] == 14 for r in rows),
                "mean_unmet_kWh": round(mean(r[3] for r in rows) * bank.n, 2),
                "mean_wire_kWh": round(mean(r[6] for r in rows) * bank.n, 2),
                "rows": [",".join(map(str, r)) for r in rows]}
    scale = {s: round(v["buses"]/v["feeders"], 2) for s, v in plan["reference_scale"].items()
             if isinstance(v, dict)}
    return {"source_anchor_rows": 36, "scenario_order": list(runs), "cases": ledger,
            "columns_per_node": "complete,technologies,families,unmet_kWh,spill_kWh,conversion_kWh,wire_kWh,network_floor_kWh,generation_kWh,request_kWh",
            "weather_sha256": hashlib.sha256(encode(tapes)).hexdigest(),
            "network_load_hours_per_AC_policy": bank.n * len(runs) * 48,
            "tabulated_buses_per_feeder": scale, "repeated_paths": bank.paths.total(),
            "loads_per_modeled_path": round(bank.n / bank.paths.total(), 2)}


HERE = Path(__file__).resolve().parent


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest()


def encode(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def create(name, data):
    with (HERE / name).open("xb") as stream:
        stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    for action in ("seal", "capture", "verify"):
        mode.add_argument("--" + action, action="store_true")
    args = parser.parse_args()
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    files = ("protocol.json", "run.py", *protocol.get("files", []))
    hashes = {f: digest(f) for f in files}
    if args.seal:
        create("freeze.json", encode(hashes))
        return
    require(encode(hashes) == (HERE / "freeze.json").read_bytes(), "changed study inputs")
    mark = {"study": protocol["study"], "freeze_sha256": digest("freeze.json")}
    if args.capture:
        create("first-attempt.json", encode(mark))
    require((HERE / "first-attempt.json").read_bytes() == encode(mark), "wrong attempt")
    result = encode(mark | experiment(protocol))
    if args.capture:
        create("result.json", result)
    require(result == (HERE / "result.json").read_bytes(), "replay mismatch")
    print(mark["study"], "PASS", digest("result.json"))


if __name__ == "__main__":
    main()
