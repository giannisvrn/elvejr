# Elvejr: spec and checklist

Elvejr ("electricity weather", from *el* and *vejr*) is a pipeline that collects Danish electricity prices, CO₂ intensity, wind and solar production and the weather, forecasts prices beyond what the market has published, and serves a page that answers a practical question: when is electricity cheapest and cleanest in Copenhagen today, and what does a kWh actually cost a household after grid tariffs and taxes?

Status: planning. Started 4 December 2026. Switched from AWS to a free stack on 7 December 2026. Added a Board page on 8 December 2026 and dropped it on 13 December 2026, along with Rejseplanen, since there won't be a wall display. Named Elvejr on 13 December 2026.

## Why this exists

It's a complete data project that costs nothing to run: scheduled ingestion, a dbt project, time-series forecasting with honest backtests, and a public app, all on free tiers. It's also Danish, which gives an easy answer to "why Denmark?" in any interview here. AWS experience comes from my day job, so this project doesn't need to prove it.

Audience: data and engineering teams at Ørsted, Energinet, Vestas, Andel, Norlys, Danske Commodities, and any Copenhagen company hiring data engineers.

## Hard rules

- Open data with licences that allow the use, credited wherever it appears. Raw data is republished on a public Hugging Face dataset only when its licence allows redistribution. Energinet's price datasets don't clearly allow it, so prices go to a private Hugging Face dataset until Energinet confirms otherwise.
- Forecasts are always shown next to their measured accuracy and a simple baseline.
- Free tiers only. No service that needs a payment card on file. Anything that would cost money needs my OK first.
- Every time we write UI, use the ui-ux-pro-max skill (`/ui-ux-pro-max:ui-ux-pro-max`).

## Data sources

All to be checked in week 1: endpoints, licence (including redistribution) and update times.

| Source | What it gives | Notes |
|---|---|---|
| [Energi Data Service](https://www.energidataservice.dk) (Energinet) | Day-ahead prices for DK1 and DK2, CO₂ intensity (actual and forecast), production by type, wind and solar forecasts, grid tariffs (`DatahubPricelist`) | Free, no key. The day-ahead market moved to 15-minute prices in 2025 and the price dataset changed with it; confirm which dataset is current |
| [DMI open data](https://www.dmi.dk/friedata/dokumentation/authentication) | Observed weather in Denmark | Free, and no key since 2 December 2025 on `opendataapi.dmi.dk`. The old `dmigw.govcloud.dk` host still needs one, so use the new host. Fair-use rate limits apply |
| [Open-Meteo](https://open-meteo.com) | Weather forecasts | Free for non-commercial use, CC BY 4.0. Backup if DMI forecasts aren't open |
| Skatteministeriet | Electricity tax (elafgift) and VAT | A small config table, updated by hand when rates change |

Copenhagen households are in DK2 and the Radius grid area. The page shows the full price: spot price plus grid tariff by time of day, Energinet's tariffs, electricity tax and VAT.

## Architecture

```
GitHub Actions schedules ──► Python ingest jobs ──► raw JSON + curated Parquet
                                                     (Hugging Face dataset repo)
                                                              │
                                              dbt with DuckDB: staging → marts
                                                              │
                              forecast job (GitHub Actions) ──► forecasts as Parquet
                                                              │
                                        small JSON exports for the app (same dataset repo)
                                                              │
                                              Next.js on Vercel, revalidated hourly
```

| Part | Choice | Why |
|---|---|---|
| Scheduling and compute | GitHub Actions cron workflows in a public repo | Free with no minute limit for public repos. Runs can start 10 to 30 minutes late, which is fine for this data |
| Ingest | Python jobs, one per source, with retries and backoff | A failed run fails the workflow, and GitHub emails me |
| Storage | Two Hugging Face dataset repos, raw JSON and curated Parquet, partitioned by month: a public one for CC BY data and a private one for prices | Free, versioned, no card. DuckDB reads `hf://` paths directly, private ones with the token |
| Transforms | dbt with `dbt-duckdb` | Same dbt skills as DataVAR, on a different engine. Runs in seconds at this size |
| Forecasting | LightGBM, with a seasonal-naive baseline | Strong on tabular time series; the baseline keeps the results honest |
| Experiment tracking | MLflow locally, run summaries written to the dataset repo | Every forecast version is traceable |
| Serving | Small JSON files exported by dbt, read by Next.js with hourly revalidation | No API server to run. The page only needs a few small marts |
| Secrets | A fine-grained Hugging Face token (write access to the two dataset repos only) in GitHub Actions secrets | Nothing in the repo, narrowest scope possible |
| Monitoring | Workflow failure emails, plus a daily freshness check that opens a GitHub issue when a source is stale | A data freshness limit per source |
| App | Next.js on Vercel's free tier, at `elvejr.vercel.app` | Same setup as DataVAR. A free address, good enough for a CV link |

GitHub turns off scheduled workflows in a public repo after 60 days without activity. The pipeline commits a small `status.json` each day, which keeps the repo active and also feeds the Pipeline page.

## Forecasting

- Day-ahead prices for tomorrow are published around midday, so tomorrow's prices are known. The forecast covers the days after that, from day 2 to day 7.
- Features: hour and day of week, holidays, wind and solar forecasts, temperature, prices in neighbouring zones, recent prices.
- Evaluation: a rolling-origin backtest over at least a year, by horizon (day 2 to day 7). Report MAE and how well the forecast ranks the cheapest hours, since the page is about picking hours, against two baselines: same hour last week, and the mean of the last four weeks.
- Also forecast CO₂ intensity if Energinet's own forecast leaves room to improve; otherwise show theirs and say so.

## The app

A clickable mock with sample data is in `mockups/ui-mock.html`.

| Page | Contents |
|---|---|
| Today | Full household price and CO₂ intensity by hour for today and tomorrow, the cheapest and cleanest blocks marked (for a dishwasher, a laundry run, charging a car) |
| Forecast | Day 2 to day 7 with uncertainty bands and the backtest accuracy next to it |
| Explain | Why prices moved: wind production, imports, demand. One chart per driver |
| Pipeline | Freshness per source, last run of each job, failures, free-tier usage |

## Repo layout

```
elvejr/
├── CLAUDE.md, SPEC.md, README.md
├── .github/workflows/  ingest, dbt, forecast, freshness check, CI
├── ingest/             Python jobs, one per source, with tests
├── dbt/                dbt project for DuckDB
├── forecast/           training, backtest, MLflow, the forecast job
├── mockups/            UI mock with sample data
└── app/                Next.js
```

## Checklist

### Week 1: data and foundation
- [ ] Check every source: current datasets, licence (including redistribution), update times, rate limits. Endpoints and licences checked, see `docs/sources.md`. Still open: the price licence (below)
- [x] Local repo skeleton: git, folders, `.gitignore`, `pyproject.toml`
- [x] Set up the GitHub repo `elvejr` (public), the Hugging Face dataset repos `elvejr` (public) and `elvejr-prices` (private), and the Vercel project `elvejr`; store the HF token as an Actions secret
- [x] Ingest jobs for prices, CO₂, production, tariffs and weather, with retries, on scheduled workflows
  - [x] Prices: `ingest/prices.py` with tests, tried against the live API, and the `ingest-prices` workflow. It runs for real once the private HF repo and token exist
  - [x] CO₂: `ingest/co2.py` (measured and Energinet's forecast, DK1 and DK2) with tests and the hourly `ingest-co2` workflow, to the public dataset
  - [x] CO₂ glitches: values outside 0 to 1500 g/kWh are dropped and logged, and the job fails only if they're over 1% of a month (see `docs/sources.md`)
  - [x] Shared month-by-month runner (`ingest/job.py`). It fetches 6 months per request, because Energinet's rate limit on GitHub runners can mean a 5-minute wait per request, and commits each batch, so a failed backfill keeps what it already fetched
  - [x] Production and wind/solar forecasts: live 5-minute production and exchange, hourly settlement, Energinet's wind and solar forecasts (`ingest/production.py`, hourly, 14-day lookback)
  - [x] Backfill production from January 2024
  - [x] Tariffs: `ingest/tariffs.py` (Radius C-customer grid tariff by hour, Energinet transmission and system tariffs, and elafgift, all from `DatahubPricelist`, back to 2020) with tests and the daily `ingest-tariffs` workflow, to the public dataset. Elafgift is in the data, so the hand-kept table only needs VAT
  - [x] Weather: Open-Meteo forecasts at four points with leads of 0 to 7 days, DMI observations at Copenhagen Airport (`ingest/weather.py`, every 3 hours)
  - [x] Backfill weather from March 2024 (Open-Meteo's lead-time archive starts 2024-03-12)
- [x] Logo and favicon: four bars, three olive ones hanging from the top and a short pink one sitting low for the cleanest hour (`brand/`, with the browser-tab, Apple and app icons in `app/`). The e-wave concept is kept in `brand/archive/`. App palette changed to cream `#F0E5DB`, olive `#474329` and pink `#FC75B4`
- [ ] Email Energinet to ask what licence covers Day-Ahead and Elspot prices
- [x] Backfill at least two years of history (prices, CO₂ and production from January 2024, weather from March 2024)
  - [x] Prices and CO₂ from January 2024, done 13 December 2026
- [x] CI: ruff, mypy, pytest, `dbt parse` (`ci.yml`)

### Week 2: models
- [x] dbt with DuckDB: staging and marts for hourly prices, full household price, production mix, weather (`dbt/`). Reads the Hugging Face files over `hf://`; `ELVEJR_PUBLIC_LAKE` and `ELVEJR_PRICES_LAKE` point it at local folders instead
- [x] Data tests and freshness checks: keys unique, bounds, four charges per household hour, energy balance on settled hours, source freshness in `sources.yml`
- [ ] Baselines and the LightGBM forecast, rolling-origin backtest, MLflow runs
- [ ] Scheduled forecast job writing to the dataset repo

### Week 3: app and write-up
- [x] Scheduled dbt build (`build.yml`, :50 past each hour): CO₂ models and export hourly; everything, `dbt source freshness` and `status.json` once a day. Keeps Hugging Face reads to about a sixth
- [x] JSON exports for the app (`exports/co2_dk2.json`, `exports/status.json` in the public dataset; only public marts are exported, prices stay private), plus `status/status.json` committed daily. Today reads the export and falls back to Energinet if it's missing or over 3 hours old
- [x] Squash the Hugging Face dataset history weekly (`squash.yml`, Sundays; skips repos under 50 commits): hourly jobs rewrite this month's files, and every old version is kept
- [ ] Next.js app: Today, Forecast, Explain, Pipeline
  - [x] First pass for the Vercel preview: app shell, Today with live CO₂ and the cleanest hours (reads Energinet directly, hourly, until the JSON exports exist), Pipeline with live GitHub Actions status, Forecast and Explain marked as not built yet
  - [x] Vercel project `elvejr` with root directory `app`, live at https://elvejr.vercel.app
- [ ] Freshness check workflow that opens an issue when a source is stale
- [ ] README with architecture, backtest results and known limits (humanizer)
- [ ] CV bullets with real numbers


## Definition of done

- The whole pipeline runs from the repo's workflows, and the README explains how to set it up from scratch.
- It costs $0 a month, and no service has a payment card on file.
- The only secret is a fine-grained Hugging Face token, scoped to the two dataset repos and stored as an Actions secret.
- The backtest numbers in the README come from a script anyone with the repo can rerun.
- Every source is credited where its data appears.

## Open questions

- Danish and English on the page, or English only?
- Forecast prices only, or CO₂ as well?
- Energinet excludes Day-Ahead and Elspot prices from CC BY 4.0, and the terms don't say what applies instead. Decided 13 December 2026: prices go to a private Hugging Face dataset until Energinet answers.
