# Distribution networks

**Feeder coordination preserved more service in three out of four 10,000-load scenarios.** It also increased line losses against centralized allocation in all four. Under the heat wave, local discharge served slightly more demand than either coordinated policy. No strategy achieved uniform improvement on both service and loss.

- [EN-06 · Storage allocation on constrained radial feeders](studies/EN-06/README.md)
- [EN-06 · Does the EN-03 supply mix survive distribution losses?](studies/EN-06/transfer/README.md)

## Reproduce

Run the following offline checks from this repository using CPython 3.12. Each check preserves the original observations.

```sh
python3.12 -B studies/EN-06/run.py --verify
python3.12 -B studies/EN-06/transfer/portable/run.py --verify
```

The [transfer correction](studies/EN-06/transfer/README.md#numerical-correction) preserves the archived run and changes how the feeder handles roundoff at the dispatch target. The linked reports describe the data sources and limits.
