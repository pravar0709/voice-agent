# Architecture — Concurrent Voice/Text Computer-Use Agent

## Overview

`agent.py` decouples **perception** (`observe`), **listening** (`voice` / `typed`), **inference** (`run_instruction`), and **execution** (`execute`) into concurrent `asyncio` tasks coordinated by shared state (`frame`, `version`, `stale`, `actions`).

```mermaid
flowchart LR
    O["observe() (10 FPS mss + PIL)"] -->|latest frame + hwnd| F["self.frame"]
    V["voice() (Deepgram nova-3 WS)"] -->|barge-in + final text| S["submit(text, t0)"]
    T["typed() (stdin)"] --> S
    S -->|version++, cancel old task| I["run_instruction() (Gemini stream)"]
    F -->|latest frame| I
    I -->|complete JSON lines| Q["asyncio.Queue (actions)"]
    Q --> E["execute() (staleness + hwnd guard)"]
    E -->|fresh grab_raw() moved() check| P["perform() (PyAutoGUI)"]
```

## Runtime Configuration

- **Primary model:** `gemini-3.5-flash-lite` with `reasoning_effort="minimal"`
- **Fallback model (on 429 / 500 / 503):** `gemini-3.1-flash-lite`
- **API transport:** Gemini OpenAI-compatible endpoint (`https://generativelanguage.googleapis.com/v1beta/openai/`) using `AsyncOpenAI` with `API_KEY` loaded from environment or `.env`
- **Speech-to-text:** Deepgram `nova-3` streaming WebSocket (`16kHz`, `linear16`, `interim_results=true`, `endpointing=300`) using `DEEPGRAM_API_KEY`

## Four Concurrent Loops

1. **`observe()` (Perception):**
   - Runs at ~10 FPS on a dedicated single-thread `ThreadPoolExecutor(1)` (`mss` uses thread-local Windows GDI handles).
   - `grab_raw()` captures the primary monitor and scales to `1280x1280`.
   - `capture(skip_unchanged=True)` compares against the previous frame (`ImageChops.difference` mean < 0.5) and skips redundant JPEG/base64 encoding when the screen is static, only refreshing `(hwnd, timestamp)`. This keeps `capture_thread` unblocked for fresh pre-click checks.
2. **`voice()` / `typed()` (Listening):**
   - `voice()` streams 16 kHz PCM from `sounddevice.RawInputStream` to Deepgram `nova-3`.
   - **Barge-in:** As soon as Deepgram reports non-empty `transcript`, `self.interrupt()` increments `self.version` and cancels any in-flight inference task.
   - `t0` is anchored to Deepgram's word end timestamp (`start + end`) so latency measures from actual end of speech.
3. **`run_instruction()` (Inference):**
   - **Concurrent mode:** Reads the already-captured `self.frame` (`0 ms` capture delay), opens a streaming `chat.completions.create(stream=True)` request, and parses each newline-delimited JSON command (`click`, `type`, `key`, `scroll`, `wait`, `done`) as soon as its `\n` arrives.
   - **Sequential mode (`--mode sequential` / `--no-fast`):** Captures synchronously after instruction arrival, sends a non-streaming request, and waits for the full completion before pushing any actions.
   - **Resilience:** `warmup()` pre-establishes TLS/HTTP2 at startup; `create()` retries `429/500/503` on `gemini-3.5-flash-lite` before falling back to `gemini-3.1-flash-lite`.
4. **`execute()` & `perform()` (Execution):**
   - **Version gating:** Drops any queued action whose `version != self.version` (from barge-in or `stop`).
   - **Pre-click UI movement guard:** Before any `click` in concurrent mode, if `self.frame` is >30 ms old, `capture_raw()` grabs a fresh `PIL.Image` (~1–15 ms, no JPEG/base64) and `moved()` checks a 60×60 px crop around `(x, y)` (`mean diff > 12` triggers `self.stale = True` and re-planning).
   - **Wrong-window typing guard (Windows):** `grab()` records `GetForegroundWindow()`. Before `type` starts—and before every 10-character chunk inside `perform()`—`execute()` verifies the foreground `hwnd` still matches `expected_hwnd` (updated after intentional `click`/`key` actions), aborting and re-planning if focus shifted unexpectedly.

## Per-Command Timing Instrumentation

Every executed command logs:
- `speech_end` (`0 ms` reference)
- `submit` (input/endpointing arrival)
- `req_sent` (API request dispatched)
- `first_token` (first streamed delta or full sequential response)
- `cmd_ready` (first complete JSON command parsed)
- `action_exec` (action execution complete)

## Next-Phase Implementations Added

1. **Local fast-path (`fast_path()` in `agent.py`):** Deterministic non-visual commands (`scroll down`, `scroll up`, `open a new tab`, `close tab`, `go back`, `refresh`, `focus address bar`) execute in **0–1 ms** locally in `concurrent` mode without waiting on the VLM (bypassed in `--mode sequential` / `--no-fast`).
2. **Opt-in Bidirectional Streaming (`--live`):** Connects a persistent `websockets` session to Gemini's `BidiGenerateContent` endpoint (`LIVE_MODEL`, default `gemini-3.1-flash-live-preview`) with `responseModalities: ["AUDIO"]` and `tools` function declarations (`click`, `type`, `key`, `scroll`, `reply`, `open_url`, `wait`, `done`). Streams changed JPEG frames via `realtimeInput.video` and sends user turns via `clientContent`, automatically falling back to `gemini-3.5-flash-lite` REST streaming if the Live model is unavailable.
3. **Remaining future work:** Server-side prompt/context caching (`CachedContent`) and regional co-location to further reduce visual `click` TTFT.
