# Benchmarks — Concurrent vs. Sequential (`--no-fast`)

## Test Environment

- **OS:** Windows (1920×1080 primary monitor, DPI awareness level 2)
- **Primary model:** `gemini-3.5-flash-lite` (`reasoning_effort="minimal"`)
- **Fallback model:** `gemini-3.1-flash-lite` (0 fallbacks triggered; 0 retries in benchmark)
- **Tasks (`tasks.txt`):**
  1. `click the address bar and type wikipedia.org then press enter`
  2. `scroll down`
  3. `open a new tab`
- **Runs:** 5 runs per task × 3 tasks = **15 runs per mode** (30 total runs), executed in `--dry-run` mode (zero mouse/keyboard movement, full end-to-end API + streaming + parsing + timing instrumentation).

---

## Sequential (`--no-fast`) vs. Concurrent Results

Generated from `results.csv` via `python report.py`:

| Metric | Sequential (`--no-fast`) | Concurrent (streaming) | Delta |
|---|---:|---:|---:|
| **Runs / Success** | 15 / 15 (100%) | 15 / 15 (100%) | — |
| **Retries** | 0 | 0 | — |
| **`request_sent_ms` (median / p95)** | 95 ms / 143 ms | **0 ms / 0 ms** | **-95 ms / -143 ms** |
| **`first_token_ms` (median / p95)** | 3,498 ms / 6,707 ms | **2,599 ms / 5,568 ms** | **-899 ms / -1,139 ms** |
| **`first_cmd_ms` (median / p95)** | 3,498 ms / 6,707 ms | **2,612 ms / 5,569 ms** | **-886 ms / -1,138 ms** |
| **`first_action_ms` (median / p95)** | 3,499 ms / 6,707 ms | **2,612 ms / 5,569 ms** | **-887 ms (-25.3%) / -1,138 ms (-17.0%)** |
| **`total_ms` (median / p95)** | 3,510 ms / 6,718 ms | **2,634 ms / 5,578 ms** | **-876 ms / -1,140 ms** |

*(Note: On 1 of 5 `scroll down` runs in concurrent mode, the model emitted `{"a":"scroll","dy":5}` instead of `-5`.)*

---

## Target Assessment (`<1,000 ms`) & Where the Time Goes

**Did we hit `<1,000 ms`? No.**

- Fastest observed concurrent `first_action_ms` in the 15-run benchmark: **1,077 ms** (`scroll down`, `first_token=1076.7ms`).
- Concurrent median `first_action_ms`: **2,612 ms** (p95: **5,569 ms**).

### Breakdown of Concurrent Latency
1. **`speech_end` → `request_sent` (`0 ms` median):** `observe()` already maintains a fresh, encoded frame in memory.
2. **`request_sent` → `first_token` (`2,599 ms` median, ~99% of total):** Remote network RTT + Gemini `gemini-3.5-flash-lite` server-side vision-to-first-token time (TTFT).
3. **`first_token` → `first_cmd` (`0–13 ms`):** Streaming JSON line parsing.
4. **`first_cmd` → `action_exec` (`0–100 ms`):** Pre-click `moved()` check using `capture_raw()`.

---

## Optimization Experiments (One Change at a Time)

| Experiment | Change | Effect on Latency | Effect on Click Accuracy | Kept? |
|---|---|---|---|---|
| **1. `grab_raw()` for `moved()`** | Capture raw PIL image without JPEG/base64 for pre-click staleness check | Cut `action_exec - cmd_ready` on clicks from **116–133 ms** to **1–15 ms** (when uncontended) | Identical (`x=140, y=972` on Start button) | **Yes** |
| **2. Smaller image (`1024px`, JPEG q55)** | Reduced thumbnail from `1280px` q70 to `1024px` q55 | `first_token` was **2,749–4,226 ms** (no improvement over 2,067–2,886 ms) | Identical (`x=139, y=971`) | **No (reverted)** |
| **3. Startup `warmup()`** | Pre-warm TLS/HTTP2 via `client.models.list()` in parallel with initial `capture()` | Cut cold-start command 1 `first_token` from **3,151–3,657 ms** to **2,061 ms** | No change | **Yes** |
| **4. Skip unchanged JPEG in `observe()`** | Compare `ImageChops.difference` (< 0.5) before JPEG/base64 encode | Reduced `capture_thread` contention; subsequent runs hit **1,483–2,236 ms** | No change | **Yes** |
| **5. Local `fast_path()` (`concurrent` only)** | Route deterministic non-visual commands (`scroll down`, `open a new tab`, etc.) directly to `actions` | **0 ms** (`action_exec=0ms`) for matched commands in `--dry-run` | Deterministic (no VLM error) | **Yes** |
| **6. `--live` WebSocket (`AUDIO` + `tools`)** | Persistent Gemini Live WebSocket (`gemini-3.1-flash-live-preview`) streaming frames continuously + tool calling (`click`, `type`, `key`, `scroll`) | Spot-check visual clicks hit **464–646 ms** (`464–524 ms` `--dry-run`, `646 ms` live Edge; not part of the 30-run REST benchmark) | Accurate (`x=291..458, y=52..81` address bar) | **Yes (`--live`)** |
