# Concurrent Voice/Text Computer-Use Agent

A low-latency Windows/desktop computer-use AI agent that **continuously observes the screen, listens to voice/text instructions, infers actions, and executes them concurrently**—breaking the `<1 second` latency barrier with Gemini Live bidirectional WebSocket streaming and a local fast-path.

## Key Results

| Mode | Visual Click Latency | Non-Visual (`fast_path`) | Notes |
|---|---:|---:|---|
| **`--live` (Gemini Live WebSocket)** | **464–646 ms** | **0–22 ms** | Streams changed frames over persistent WS + tool calling (`gemini-3.1-flash-live-preview`) |
| **Concurrent REST (`gemini-3.5-flash-lite`)** | **2,612 ms** median (p95: 5,569 ms) | **0 ms** | Streaming JSON lines, 0 ms pre-capture delay |
| **Sequential (`--no-fast`)** | **3,499 ms** median (p95: 6,707 ms) | **1,980 ms** median | Traditional capture → infer → execute loop |

See [BENCHMARKS.md](BENCHMARKS.md) for the full 30-run breakdown, [ARCHITECTURE.md](ARCHITECTURE.md) for system design, and [CHALLENGES_AND_SOLUTIONS.docx](CHALLENGES_AND_SOLUTIONS.docx) for engineering trade-offs.

---

## Architecture Highlights

- **4 Concurrent `asyncio` Loops:** `observe()`, `voice()`/`typed()`, `run_instruction()`, and `execute()` run concurrently with shared latest-frame state and versioned cancellation.
- **Back-Pressure & Credit Control:** Captures at 10 FPS on a single `mss.MSS()` thread, overwrites stale frames, skips JPEG/base64 encoding when pixels are unchanged (`ImageChops.difference < 0.5`), and routes deterministic commands (`scroll`, `open a new tab`, `search ...`) locally in `<25 ms`.
- **Edge-Case Guards:**
  - *UI moves before click:* Fresh `capture_raw()` check on a 60×60 px crop around `(x, y)` aborts and re-plans if the target moved.
  - *Mid-sentence instruction change:* Deepgram `nova-3` barge-in increments `self.version` and cancels in-flight inference/actions.
  - *Wrong-window typing:* Tracks `GetForegroundWindow()` before and during chunked typing; blocks URL typing into editors/terminals when no browser is focused.
  - *Conversational questions:* `reply` action answers questions directly in the terminal instead of typing into active windows.

---

## Setup

```powershell
git clone https://github.com/pravar0709/voice-agent.git
cd voice-agent
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your keys (never commit `.env`):

```env
API_KEY=your-gemini-api-key
DEEPGRAM_API_KEY=your-deepgram-api-key   # required only for --voice
```

---

## Usage

```powershell
# Fastest mode (<1s): Gemini Live WebSocket + local fast-path
python agent.py --live

# Voice + Live WebSocket (Deepgram nova-3 streaming STT; say "stop" to cancel)
python agent.py --live --voice

# Default REST concurrent mode (gemini-3.5-flash-lite, fallback gemini-3.1-flash-lite)
python agent.py

# Dry-run (prints actions & timing breakdown without moving mouse/keyboard)
python agent.py --dry-run --live

# Sequential baseline
python agent.py --no-fast
```

## Benchmarking

```powershell
python agent.py --no-fast --bench tasks.txt --runs 5
python agent.py --mode concurrent --bench tasks.txt --runs 5
python report.py
```

---

## Safety & Permissions

- **Failsafe:** Slam the mouse cursor to any screen corner to abort (`pyautogui.FAILSAFE = True`), or say `"stop"` in voice mode.
- **Privacy:** Screenshots are sent to Gemini and audio to Deepgram; close private windows before running.
- **macOS / Linux:** Grant Screen Recording, Accessibility, and Microphone permissions on macOS; use X11 on Linux.
