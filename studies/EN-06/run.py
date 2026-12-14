"""Causal evening allocation with constrained balanced AC feeder replay."""

import argparse
import hashlib
import json
from pathlib import Path

from math import sqrt


def sweep(loads, impedance):
    # Constant complex loads in per unit, sending slack phasor fixed at 1.
    voltage = [1 + 0j] * len(loads)
    current = [0j] * len(loads)
    for _ in range(24):
        branch = 0j
        for i in reversed(range(len(loads))):
            branch += (loads[i] / voltage[i]).conjugate()
            current[i] = branch
        error = 0
        v = 1 + 0j
        for i, current_i in enumerate(current):
            v -= impedance * current_i
            error = max(error, abs(v - voltage[i]))
            voltage[i] = v
        if error < 1e-13:
            return voltage, current
    raise ValueError("unresolved AC iteration")


def resolve(request, disconnected, p):
    sbase = p["base_kVA"]
    z = complex(*p["branch_impedance_pu"])
    floor, ceiling = p["voltage_pu"]
    limit = p["ampacity_pu"]
    loads = [complex(w, .22 * w) / sbase for w in request]

    def at(fraction):
        v, i = sweep([s * fraction for s in loads], z)
        good = max(map(abs, i)) <= limit and all(floor <= abs(x) <= ceiling for x in v)
        return good, v, i

    if disconnected:
        return 0., 0., 0., None
    good, voltage, current = at(1.)
    scale = 1.
    if not good:
        lo, hi = 0., 1.
        for _ in range(12):
            mid = (lo + hi) / 2
            if at(mid)[0]:
                lo = mid
            else:
                hi = mid
        scale = lo
        good, voltage, current = at(scale)
    require(good, "infeasible network action")
    # Independent complex power reconstruction solely from solved voltages.
    path = [1 + 0j, *voltage]
    flows = [(x - y) / z for x, y in zip(path, voltage)] + [0j]
    residual = max(abs(v * (a - b).conjugate() - s * scale)
                   for v, a, b, s in zip(voltage, flows, flows[1:], loads))
    loss = z.real * sum(abs(i)**2 for i in current) * sbase
    grid = current[0].real * sbase
    require(residual < 1e-8 and abs(grid - scale * sum(request) - loss) < 1e-7, "Kirchhoff audit")
    return scale, grid, loss, (min(map(abs, voltage)), max(map(abs, voltage)), max(map(abs, current)))


def dispatch(policy, stock, net, estimates, time, p):
    store = p["storage"]
    eta, power = store["eta_each"], store["power_kW"]
    if time < 3:
        charge = min(power, max(-net, 0), (store["capacity_kWh"] - stock) / eta)
        return charge, 0., stock + charge * eta
    available = stock * eta
    if policy == "local":
        desired = max(0., net)
    else:
        desired = available * estimates[0] / sum(estimates)
    discharge = min(power, available, max(desired, available - power * (5-time)))
    return 0., discharge, max(0., stock - discharge / eta)


def demand(index, phase, hour):
    base = .75 + .05 * ((index * 17 + 3) % 11)
    return base * (3.85 if phase == hour else 2.05)


def window(n, scenario, policy, p):
    multiplier, shift, outage = scenario
    feeders = []
    width = p["max_feeder_length"]
    forecast = [0., 0., 0.]
    for f, start in enumerate(range(0, n, width)):
        customers = list(range(start, min(start + width, n)))
        phase = (f * 7 + 1) % 3
        projected = [sum(demand(k, phase, h) for k in customers) for h in range(3)]
        forecast = [a + b for a, b in zip(forecast, projected)]
        feeders.append((customers, phase, projected))
    stored = [0.] * n
    shortfall = [0.] * n
    demand_kwh = pv = imports = exports = spill = wire = conversion = peak = 0.
    interventions = islands = 0
    vmin, vmax, amp = 1., 1., 0.
    for t in range(6):
        gross_import = 0.
        for f, (customers, phase, projected) in enumerate(feeders):
            disconnected = outage and t == 4 and f % 7 == 0
            islands += int(disconnected)
            net = []
            for k in customers:
                nominal = .75 + .05 * ((k * 17 + 3) % 11)
                load = nominal if t < 3 else multiplier * demand(k, (phase + shift) % 3, t - 3)
                solar = (2.1, 3.9, 2.2, 0, 0, 0)[t] * (.3 + (k * 13 % 19) / 14)
                estimates = forecast[t-3:] if t >= 3 else []
                if policy == "hierarchical" and t >= 3:
                    # Only present feeder demand is observed. Future entries retain the forecast.
                    estimates = [load / nominal * len(customers), *projected[t-2:]]
                    cap_kw = p["ampacity_pu"] * p["base_kVA"]
                    if disconnected:
                        estimates[0] += cap_kw
                    estimates = [max(1., x - .8 * cap_kw) for x in estimates]
                charge, discharge, end = dispatch(policy, stored[k], load - solar, estimates, t, p)
                require(0 <= end <= p["storage"]["capacity_kWh"] + 1e-12, "battery bounds")
                conversion += charge - discharge - (end - stored[k])
                stored[k] = end
                demand_kwh += load
                pv += solar
                net.append(load - solar + charge - discharge)
            scale, grid, loss, check = resolve(net, disconnected, p)
            interventions += int(not disconnected and scale < 1)
            wire += loss
            gross_import += max(0, grid)
            exports += max(0, -grid)
            for k, w in zip(customers, net):
                shortfall[k] += (1 - scale) * max(0., w)
                spill += (1 - scale) * max(0., -w)
            if check:
                vmin, vmax, amp = min(vmin, check[0]), max(vmax, check[1]), max(amp, check[2])
        peak = max(peak, gross_import)
        imports += gross_import
    require(max(stored) < 1e-10, "terminal inventory")
    gap = pv + imports + sum(shortfall) - demand_kwh - wire - conversion - spill - exports
    require(abs(gap) < 1e-6, "aggregate energy balance")
    result = {"demand_kWh": demand_kwh, "pv_kWh": pv, "imports_kWh": imports, "exports_kWh": exports,
              "unserved_kWh": sum(shortfall), "worst_customer_kWh": max(shortfall), "spill_kWh": spill,
              "line_loss_kWh": wire, "storage_loss_kWh": conversion, "gross_peak_kW": peak,
              "min_V_pu": vmin, "max_V_pu": vmax, "max_I_pu": amp}
    return {k: round(v, 6) for k, v in result.items()} | {
        "customers_short": sum(x > 1e-9 for x in shortfall),
        "limited_feeder_hours": interventions, "disconnected_feeder_hours": islands}


def experiment(p):
    voltage, _ = sweep([.5 + 0j], .05)
    require(abs(voltage[0] - (1 + sqrt(.9))/2) < 1e-10, "two-bus test")
    require(resolve([0., 0.], False, p)[:3] == (1., 0., 0.), "no-load ideal")
    require(resolve([5.], True, p)[:3] == (0., 0., 0.), "outage")
    rows = {}
    for n in p["nodes"]:
        rows[n] = {}
        for case, values in p["event_scenarios"].items():
            arms = rows[n][case] = {a: window(n, values, a, p) for a in p["policies"]}
            for key in ("demand_kWh", "pv_kWh", "storage_loss_kWh"):
                require(len({x[key] for x in arms.values()}) == 1, "matched service and storage throughput")
    return {"results": rows, "solved_load_hours": sum(p["nodes"]) * 6 * len(p["policies"]) * len(p["event_scenarios"])}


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
