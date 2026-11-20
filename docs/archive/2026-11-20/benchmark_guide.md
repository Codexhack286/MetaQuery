# Benchmark wrap-up guide

> Archived source snapshot, 2026-11-20. Current benchmark availability, caveats
> and commands are in [experiments](../../experiments.md#benchmark-status).

## Official benchmark: JOB/IMDB

JOB is the best-fit external benchmark for this project because it stresses
multi-join plan selection. The canonical archive is available at
<http://event.cwi.nl/da/job/imdb.tgz>. Do not commit the archive or extracted
data.

After loading the official schema and data into the shadow PostgreSQL instance:

```powershell
uv run python benchmarks/job/setup.py --check
uv run python experiments/job_sweep.py --trials 5 --seed 42
```

The raw JSON is written to
`experiments/results/job-sweep/results.json`. Repeat with seeds 43 and 44 for
an independent check. Report medians, plan divergence, correctness, and
end-to-end validation overhead. A candidate is not a promotion merely because
it is faster in this sweep.

## Existing application: AdaptiveShop

AdaptiveShop is the end-to-end application example. Its schema and ER mapping
must remain unchanged. Run:

```powershell
make shop-seed
uv run python experiments/shop_sweep.py --trials 5
```

For the web demonstration:

```powershell
uv run uvicorn shop.app:create_app --factory --port 8000 --loop "asyncio:SelectorEventLoop"
```

Use `/analytics` to show the application workload and `/optimize` to show
shadow-only candidate validation. `/optimize` is display-only and does not
persist policy.

## Interpreting promotion diversity

Count observed promotions by candidate family (`join`, `scan`, `parallel`,
`cost`, and so on) only after correctness, repeated measurement, and positive
net benefit checks pass. If only one family promotes, report that as a result;
do not tune thresholds or fabricate a second family to make the result look
more diverse.
