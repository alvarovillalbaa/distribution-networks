# EN-06 · Does the EN-03 supply mix survive distribution losses?

**Accounting for feeder limits cut the selected mix's complete-service count from 27 to 16 of 48 new weather and demand combinations.** All 16 still received at least 1% of their delivered energy from each of the 14 technologies, covering ten primary families. The equal-capacity priority benchmark met every request in 15 windows, only one of which reached ten families.

| Dispatch and delivery model | Allocation | Complete / 48 | Complete with 10 families | Mean unmet MWh | Mean wire loss MWh |
| --- | --- | ---: | ---: | ---: | ---: |
| Single bus | Reference | 20 | 1 | 63.45 | 0.00 |
| Single bus | Selected | 27 | 27 | 24.01 | 0.00 |
| Bus schedule applied to feeders | Reference | 0 | 0 | 81.40 | 11.88 |
| Bus schedule applied to feeders | Selected | 0 | 0 | 55.90 | 12.83 |
| Feeder-aware target | Reference | 15 | 1 | 75.84 | 12.04 |
| Feeder-aware target | Selected | 16 | 16 | 46.79 | 13.11 |

Mean demand was 914.65 MWh per 48-hour event. Under feeder-aware scheduling, the selected mix served more energy in 27 combinations and tied in 21 at the recorded precision. All 16 cold combinations still experienced a deficit. The network alone left 35.94 MWh of demand unserved on average, even before supply scarcity. Further research should compare feeder upgrades and local storage at matched service.

## Numerical correction

The [1.0.1 archive](result.json) recorded 19 ties and two apparent disadvantages of 0.42 kWh each. A [review of the original replay](https://github.com/alvarovillalbaa/distribution-networks/pull/1) reported a different result on CPython 3.12.3. In the first cold baseline window for seed 72959, lowering available power by one representable step at hour 6 reproduced the reported change in unmet energy from 10.856290 to 10.856331 kWh per node. A strict comparison had triggered another constrained solve even when the supply matched the target to floating-point precision.

[Version 1.0.2](portable/protocol.json) treats gaps up to 16 units in the last place of the sending-end requirement as equality. The runner checks both a one-step perturbation and a real shortfall. All energy audits and service thresholds remain unchanged. Ten of 288 dispatch rows changed at the recorded precision. Both apparent disadvantages became ties. Mean unmet energy for the selected coupled design fell from 46,791.59 to 46,791.36 kWh, with the same service and diversity classifications in every row. The table above rounds both versions to the same values. The successor reuses all exposed cases.

## Evidence transferred

The [projection](project.py) verifies four producer SHA-256 digests and extracts the selected design, reference, model coefficients, six heating profiles and 36 archived outcome rows from EN-03. The portable [input](source.json) allows offline replay. Run `python3.12 -B project.py` here with the original energy-orchestration repository alongside distribution-networks to check provenance again.

The EN-03 choice uses variable, steady and flexible technology weights of 1, 2 and 3, with proportional dispatch. The reference gives each technology equal capacity and serves flexible resources in priority order. Both use 5.2 kW, 2 kWh of storage and a 1 kW converter per customer equivalent, pooled upstream. Total capacity is 52 MW. There is no second set of onsite batteries or PV panels. The comparison changes sizing and dispatch jointly.

Version 1.0.0 [failed its first archived comparison](v1.0.0/failure.json) before any new weather was generated. Restoring the producer's offshore wind phase of 0.5 radians reproduced all 36 rows at the original six-decimal precision. Only then did version 1.0.1 generate eight new synthetic 48-hour weather tapes. Each has 16 correlated sun and wind draws and a new pair of water and plant-availability factors. The tapes were excluded from allocation selection and differ from every original weather tuple. The same six exposed demand profiles are crossed with each tape. These are eight new weather cases, without new measured data or new demand evidence.

## What the network represents

Each arm uses 10,000 demand nodes over 304 paths. The [parent AC solver](../run.py) resolves repeated paths once with multiplicity and handles the short final path separately. Per AC arm, 23,040,000 load-hours are represented. The single-bus arm has no transmission cost. The uncoupled arm applies its schedule directly with no reserve for wire losses, so even a small deficit fails the complete-service criterion. The coupled arm targets feasible sending-end demand, including wire losses, before committing generation and storage. Both AC arms reduce requests proportionally under scarcity and solve again. Recovered line loss becomes spill. This fallback is conservative and does not establish optimal allocation.

The source-to-customer ledger includes energy stored and discharged, conversion loss, line loss, curtailed energy, unmet demand, and source attribution. The wiring model and thermostat requests remain synthetic. Results use electricity at the customer boundary. They cannot establish thermal comfort or demonstrate a utility-scale deployment.

The [NREL SMART-DS tables, slides 18–19](https://docs.nlr.gov/docs/fy20osti/71099.pdf#page=18) list 166,376 buses and 164 feeders for the Greensboro test system and 3,371,941 buses and 2,388 feeders for the Bay Area example. Dividing the published totals gives approximately 1,014 and 1,412 buses per feeder. Our paths average only 32.89 demand nodes. Electrical buses and customer loads are distinct counts. This comparison illustrates how much topology is missing from this reduced model. We did not import the [public OpenDSS circuits](https://data.openei.org/submissions/2981).

## Reproduction

Run `python3.12 -B portable/run.py --verify` here. It verifies the [original inputs](freeze.json), archived output and [successor inputs](portable/freeze.json), then requires byte-identical [successor results](portable/result.json). The original command `python3.12 -B run.py --verify` is retained for historical diagnosis. Its output can vary across platforms. The local freezes record identity without independent preregistration.
