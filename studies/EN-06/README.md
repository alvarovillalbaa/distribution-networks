# EN-06 · Storage allocation on constrained radial feeders

**Feeder coordination preserved more service in three out of four 10,000-load scenarios.** It also increased line losses against centralized allocation in all four. Under the heat wave, local discharge served slightly more demand than either coordinated policy. No strategy achieved uniform improvement on both service and loss.

| Scenario at 10,000 loads | Central unmet kWh | Local unmet kWh | Hierarchical unmet kWh | Central / hierarchical wire losses, kWh |
| --- | ---: | ---: | ---: | ---: |
| Expected timing | 3,956.4 | 5,466.9 | 0.0 | 898.3 / 916.4 |
| Shifted peak | 3,956.4 | 5,466.8 | 321.7 | 898.3 / 984.7 |
| Heat wave | 13,583.0 | 13,565.0 | 13,697.5 | 1,118.3 / 1,177.1 |
| Heat wave and outage | 16,665.1 | 16,856.7 | 16,432.2 | 1,072.3 / 1,136.7 |

In the shifted peak scenario, hierarchical control lowered the largest single-customer shortfall from 0.629 to 0.140 kWh relative to central dispatch. It also raised peak gross import from 18.18 to 20.51 MW. Comparing wire losses alone rewards curtailing customers. A useful next test would set the same allowed unserved energy for all arms before minimizing losses.

## Network and decisions

The census covers 33, 1,000 and 10,000 demand nodes excluding the slack, four event windows, three policies and six hourly decisions, for 794,376 scheduled load-hours. Each feeder has up to 33 customers along a path. All feeders share a fixed upstream voltage. Supply and demand vary across nodes but phase patterns repeat. These are authored scenarios. The [SMART-DS distribution models](https://data.openei.org/submissions/2981) offer a future external comparison. No SMART-DS model or IEEE test feeder was used.

Every customer charges from local solar surplus over three hours, then discharges during the three-hour evening. All arms match capacity, location, energy throughput and initial and final stock. For the 10,000-load cases, conversion loss was 3,949.45 kWh for each arm.

- Centralized dispatch allocates each remaining store according to the aggregate forecast. It has no feeder-level optimization.
- Local dispatch covers current deficits as early as possible.
- Hierarchical dispatch prioritizes local projected demand above a target, using observed peak timing and current outage state plus the remaining feeder forecast.

A balanced constant-power AC backward/forward sweep solves each connected feeder. The assumed complex demand has Q/P = 0.22, including signed exports. A common reduction of net exchanges provides a feasible fallback under 0.95–1.05 pu voltage and 0.94 pu current limits on a 100 kVA base. Twelve bisections approximate an admissible exchange fraction. They provide no optimality certificate. A disconnected feeder allows only onsite supply during the outage. Positive unmet demand and excess supply are reported separately.

Each solve independently reconstructs currents and nodal power from voltages. Checks include a two-bus analytic solution, zero load, disconnected load, terminal inventory and whole-window energy conservation. The [first capture failed](v1.0.0/failure.json) its 0.000001 kWh conservation test at 10,000 loads. Version 1.0.1 tightens solver convergence from 1e-10 to 1e-13 pu and retains that original test and all scenarios. The corrected run reuses exposed cases.

The model omits meshed lines, unbalance, island control, switching transients, communication failures and upstream supply limits. Its findings are conditional on the specified heuristics and topology.

## Reproduction

Run `python3.12 -B run.py --verify` in this directory. It checks [frozen inputs](freeze.json), recomputes the [registered study](protocol.json) offline, runs the checks and requires byte-identical [results](result.json). The local freeze records identity without independent preregistration. A changed model or cohort needs a successor version.
