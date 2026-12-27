# Evaluation procedures

## Deterministic evaluation

The deterministic evaluation does not call Gemini and remains the repeatable regression baseline:

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m app.evaluation.report
```

The official 40-intent deterministic benchmark reads the unchanged `dataset/intents.json` file:

```powershell
Set-Location C:\Users\DELL-PC\twiggy-genie
$env:PYTHONPATH = "backend"
.\backend\.venv\Scripts\python.exe backend\scripts\run_official_benchmark.py
```

That command writes deterministic reports under `backend/app/evaluation/reports/`. Do not present them as live Gemini measurements.

## Optional paid live Gemini evaluation

The live harness reads the same official 40 intents, builds a fresh in-memory SQLite database from the unchanged restaurant and dish data, uses a fresh user per prompt, and calls the actual Gemini Interactions API through the existing Genie service. `place_order` remains confirmation gated, and the harness checks that no order is created.

It refuses to run without **both** `--live` and `TWIGGY_LIVE_EVAL=I_APPROVE_PAID_GEMINI_CALLS`. Set `AI_API_KEY` and optional token prices only in the local server environment; never put secrets in command arguments or source files.

```powershell
Set-Location backend
$env:TWIGGY_LIVE_EVAL = "I_APPROVE_PAID_GEMINI_CALLS"
.\.venv\Scripts\python.exe scripts\run_live_gemini_evaluation.py --live --output app\evaluation\reports\live_gemini_report.json
```

This is a paid operation and has not been run during implementation. PASS/FAIL/PARTIAL uses deterministic checks over observable authoritative results; unobservable semantic expectations are PARTIAL. Provider token counts are included when returned. Cost is `null` unless usage and both prices are available.

Keep deterministic and live Gemini reports separate. Do not combine their success, token, cost, or latency totals.
