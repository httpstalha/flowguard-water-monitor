# FlowGuard — Household Water Leak Monitor

[![CI](https://github.com/httpstalha/flowguard-water-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/httpstalha/flowguard-water-monitor/actions/workflows/ci.yml)

In water-scarce Pakistani cities, a household usually learns about a
leak from the bill — weeks after a running toilet, a faulty overhead
tank float valve or an underground pipe started wasting hundreds of
litres a day. FlowGuard turns the one data source every metered
household already has — **daily meter readings in litres** — into an
early warning: it learns the household's normal weekday/weekend
pattern, detects leaks and anomaly days, forecasts the next 7/30
days, estimates the bill under a tiered tariff, puts a litres + PKR
figure on what a suspected leak has wasted, and gives prioritised
checks to run, in order.

The core is pure Python (standard library only — no
numpy/scikit-learn/pandas): a robust median/MAD baseline with
sigma-clipping, three complementary leak rules, and a
weighted-moving-average forecast. Served three ways: FastAPI REST
API, Streamlit UI, and a CLI.

## Table of Contents

- [The Problem](#the-problem)
- [Features](#features)
- [How Detection Works](#how-detection-works)
- [Quickstart](#quickstart)
- [Example](#example)
- [API](#api)
- [CLI](#cli)
- [Tariff](#tariff)
- [Dataset](#dataset)
- [Evaluation](#evaluation)
- [Project Structure](#project-structure)
- [Configuration](#configuration)
- [Limitations](#limitations)
- [Roadmap](#roadmap)
- [Author](#author)
- [License](#license)

## The Problem

A toilet flapper leaking at just 0.2 litres/minute wastes ~290
litres a day — over 8,500 litres a month, roughly a second
household's entire usage — and it is silent. A worn tank float valve
overflowing to the roof drain does the same. Daily usage already
contains the signature: the whole level shifts up and even the
quietest days stop being quiet. But nobody eyeballs 90 days of meter
numbers, so the leak runs until a shocking bill or a damp wall
announces it. FlowGuard does the eyeballing, with statistics that a
leak itself cannot easily fool.

## Features

- **Robust baseline** — median + MAD (median absolute deviation)
  with one round of sigma-clipping, so leak days do not inflate
  "normal". Separate weekday/weekend profiles; optional per-person
  usage when household size is given.
- **Leak detection, three signals** — sustained level shift,
  rising quiet-day floor (the daily-readings proxy for continuous
  minimum flow), and single-day spikes reported separately so
  guests/tanker fills are not called leaks. Severity:
  low / medium / high / critical.
- **Waste estimate** — estimated leak rate (L/day), estimated start
  date, days leaking, litres wasted and its PKR cost at the
  marginal tariff rate.
- **Forecast** — next 7 and 30 days (weighted moving average ×
  weekday/weekend factor, spike-clipped), both at the current trend
  and "if fixed" at the normal baseline.
- **Tiered-tariff bill estimate** — configurable PKR slabs with a
  per-slab breakdown and effective PKR per 1,000 L.
- **Prioritised recommendations** — meter test first, then tank
  float valve, toilet dye test, continuous-flow checks, plumber
  escalation for high/critical severity, conservation tip when
  per-person use is high.
- **Honest input validation** — negative/implausible readings,
  duplicates and too-short history are rejected with clear
  messages; gaps and zero-usage days become warnings, not silent
  wrong answers.
- **Three interfaces** — FastAPI (`/analyze`, `/bill`, `/tariff`,
  `/health`), Streamlit UI (demo scenarios, CSV upload/paste), CLI
  (`analyze`, `bill`, `demo`), all over the same service layer.
- **Offline evaluation** — seeded synthetic households with known
  injected leaks; detection precision/recall/F1 and forecast MAPE
  reported as synthetic-data results, never as real-world accuracy.

## How Detection Works

1. **Baseline.** Median and MAD of all days; days more than 2.5
   robust sigmas above the median are clipped and the profile is
   recomputed (weekday median, weekend median, 10th-percentile
   "quiet-day floor"). Sigma is floored at 8% of the median so a
   very steady household does not flag trivial wobbles.
2. **Anomaly days.** Each day gets a robust z-score against its
   weekday/weekend expectation; `z ≥ 3` and `≥ 1.25×` expected flags
   an anomaly, `≥ 2×` flags a spike.
3. **Leak rules.** A leak is suspected when either (a) the last 7
   days' median is ≥ 1.25× baseline with at least 5 of 7 days
   individually elevated (**sustained shift**), or (b) the 10th
   percentile of the last 14 days is ≥ 1.30× the normal floor and
   at least 50 L/day higher (**rising floor** — something flows
   even on the quietest days).
4. **Sizing.** Leak rate ≈ max(recent median − baseline, recent
   floor − normal floor). Start date is found by walking back
   through the elevated stretch of the 3-day rolling median,
   tolerating a few noisy dips.
5. **Forecast & bill.** Weighted moving average of the last 14 days
   (spikes clipped at 1.8× median) × weekday/weekend factor; the
   30-day total is priced through the tariff slabs. The "if fixed"
   forecast projects the baseline profile instead.

## Quickstart

```bash
git clone https://github.com/httpstalha/flowguard-water-monitor.git
cd flowguard-water-monitor
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

CLI demo (synthetic leak household):

```bash
PYTHONPATH=src python -m flowguard.cli demo --scenario leak
PYTHONPATH=src python -m flowguard.cli analyze data/sample_readings.csv \
    --household-id HH-02 --household-size 5
PYTHONPATH=src python -m flowguard.cli bill 26361
```

API:

```bash
PYTHONPATH=src uvicorn flowguard.api:app --reload
# open http://127.0.0.1:8000/docs
```

Streamlit UI:

```bash
streamlit run app.py
```

Docker:

```bash
docker compose up --build
# API on :8000, UI on :8501
```

Tests and evaluation:

```bash
python -m pytest -q
python eval/run_eval.py
```

## Example

Real output on the committed sample household `HH-02` (synthetic,
90 days, a ~280 L/day leak injected from day 61; household of 5):

```text
$ flowguard analyze data/sample_readings.csv --household-id HH-02 --household-size 5
FlowGuard report  2026-09-01 .. 2026-11-29  (90 days)
Normal usage      : 683 L/day  (weekday 649, weekend 788)
Per person        : 137 L/day  (household of 5)
Recent 7-day level: 912 L/day
LEAK SUSPECTED    : severity MEDIUM
  signals         : sustained shift=True, rising floor=True
  est. leak rate  : 267 L/day since ~2026-11-01 (29 days)
  est. wasted     : 7,737 L  (~PKR 851)
Forecast next 7d  : 6,364 L
Forecast next 30d : 27,167 L  -> bill ~PKR 2,088
If leak fixed     : 20,571 L  -> bill ~PKR 1,363

What to do, in order:
  1. Do the meter test tonight
  2. Check the overhead tank float valve
  3. Test each toilet flapper (dye test)
  4. Check for a continuous-flow leak
```

The three other sample households (normal, spike, guests) are
correctly reported as no-leak — `python scripts/check_data.py`
verifies all four.

## API

| Method | Path       | Body / notes                                   |
|--------|------------|------------------------------------------------|
| GET    | `/health`  | `{"status": "ok", "version": "0.1.0"}`         |
| GET    | `/tariff`  | Current slabs, fixed charge, currency          |
| POST   | `/analyze` | `{"readings": [{"date", "litres"}], "household_size": 5}` |
| POST   | `/bill`    | `{"monthly_litres": 20000}`                    |

Invalid histories (too short, duplicates, negative readings) return
`422` with a plain-language `detail`.

## CLI

```bash
flowguard analyze readings.csv [--household-id HH-02] [--household-size 5] [--json]
flowguard bill 20000 [--json]
flowguard demo --scenario leak|normal|spike|guests [--household-size 5] [--json]
```

Input CSV needs `date,litres` columns (extra columns are ignored;
a `household_id` column enables `--household-id` filtering). At
least 14 days are required; 60–90 days gives a much better baseline.

## Tariff

Illustrative tiered domestic tariff — real WASA / cantonment /
housing-society tariffs differ by city and connection size, so treat
these as configurable defaults, not an official schedule:

| Monthly usage        | Rate (PKR / 1,000 L) |
|----------------------|----------------------|
| First 10,000 L       | 40                   |
| Next 10,000 L        | 70                   |
| Next 20,000 L        | 110                  |
| Above 40,000 L       | 160                  |
| Fixed charge         | PKR 200 / month      |

Example: 26,361 L/month → PKR 1,999.71 (200 fixed + 400 + 700 +
699.71), an effective PKR 75.86 per 1,000 L. Slabs live in
`src/flowguard/config.py`; the fixed charge is env-configurable.

## Dataset

`data/sample_readings.csv` is **synthetic and seeded** (regenerate
with `python scripts/generate_data.py`): 4 households × 90 days —
normal, leak (~280 L/day from day 61), spike (two 2.2–2.8× days),
guests (10 days at ~1.6×, ending well before the series ends).
Base usage ≈ 110 L/person/day, weekends +18%, daily noise ≈ 12%.
No real household's meter data is included or claimed.

## Evaluation

`python eval/run_eval.py` scores 120 seeded synthetic households
(40 leak with 150–500 L/day injected from day 45–75, 40 normal, 20
spike, 20 guests; only leak is a positive label) and forecast error
on held-out last-7-days of 40 normal households:

| Metric (synthetic data)     | Result |
|-----------------------------|--------|
| Leak precision              | 1.00 (34 TP, 0 FP) |
| Leak recall                 | 0.85 (6 missed)    |
| Leak F1                     | 0.919              |
| Forecast 7-day MAPE         | 10.4%              |
| Forecast MAE                | 55 L/day           |

Missed leaks are the small ones (near 150 L/day in larger
households) that sit inside normal day-to-day noise — the detector
is deliberately conservative, because a false "you have a leak"
alarm that sends a family digging up pipes is its own harm. These
numbers describe behaviour on this synthetic generator only; they
are **not** a real-world accuracy claim.

## Project Structure

```text
flowguard-water-monitor/
├── src/flowguard/
│   ├── config.py     # tariff slabs, thresholds, env overrides
│   ├── data.py       # Reading, CSV parsing, validation, generator
│   ├── features.py   # robust baseline profile (median/MAD)
│   ├── model.py      # anomaly scoring, leak rules, forecast, bill
│   ├── metrics.py    # precision/recall/F1, MAPE, MAE
│   ├── service.py    # FlowGuard.analyze() -> WaterReport
│   ├── schemas.py    # pydantic API schemas
│   ├── api.py        # FastAPI app
│   └── cli.py        # analyze / bill / demo
├── app.py            # Streamlit UI
├── data/sample_readings.csv
├── scripts/          # generate_data.py, check_data.py
├── eval/run_eval.py  # offline evaluation -> eval/results.json
└── tests/            # 120 tests: data/features, model/metrics,
                      # service, API/CLI, edge cases
```

## Configuration

All values have safe defaults and the app runs fully offline with
no API keys (see `.env.example`): `FLOWGUARD_CURRENCY`,
`FLOWGUARD_FIXED_CHARGE_PKR`, `FLOWGUARD_MIN_DAYS`,
`FLOWGUARD_ANOMALY_Z`, `FLOWGUARD_SUSTAINED_RATIO`.

## Limitations

- **Synthetic data only.** The generator is a transparent model of
  household usage, not measured meter data; real households have
  supply cuts, tanker fills, seasonal shifts and guests that no
  rule set fully separates from leaks.
- **Daily readings size a leak; they cannot locate it.** Pinpointing
  needs the meter test, dye test, or a plumber — FlowGuard tells
  you where to look first, it is not a substitute for one.
- **A leak present from day one** becomes part of the learned
  baseline and will not be flagged; the per-person figure is the
  only hint. Likewise a guests visit that is still ongoing looks
  exactly like a sustained shift until it ends.
- **Small leaks hide in noise.** Below roughly 15–20% of normal
  usage, detection recall drops (see Evaluation).
- **Tariff is illustrative.** Configure slabs for your city/utility
  before quoting a bill figure to anyone.

## Roadmap

- Hourly smart-meter mode: true night-flow (02:00–04:00 minimum)
  detection, which catches far smaller leaks than daily totals.
- Seasonal baseline (summer/winter) and Ramadan/Eid pattern flags.
- WhatsApp/SMS alert when a new reading crosses the leak rules.
- Per-city tariff presets (WASA Lahore/Karachi, cantonments,
  housing societies) with effective dates.
- Multi-household dashboard for housing societies / landlords.

## Author

Muhammad Talha Mazhar — [github.com/httpstalha](https://github.com/httpstalha)

## License

MIT — see [LICENSE](LICENSE).
