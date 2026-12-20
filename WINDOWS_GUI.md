# Freefall Windows Desktop GUI

Native PySide6 Windows desktop companion built on top of [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) (`v0.3.0`).

## Features

- **Real-Time Live Voice (`🔴 Canlı Ses`)**: Powered by Gemini Live (`gemini-live-1`) — continuously listens to your microphone, watches your screen at ~1 fps, speaks back through your speakers, and executes mouse/keyboard actions in real time while still listening.
- **Multi-Provider Support**: Switch between **Google Gemini** (`gemini-4-helium`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3-flash-preview`), **OpenAI** (`gpt-4o-mini`, `gpt-4o`, `gpt-4.1`), **Claude (Anthropic)**, and offline **Demo** mode.
- **Safety First**:
  - **Dry-Run** (safe preview, default) vs **LIVE Kontrol** (real Windows `SendInput` control).
  - Always-on-top **Safety Confirmation Dialog** for risky actions (deleting, sending, closing windows).
  - **`Esc x2`** global emergency kill switch (within 1 second) stops everything immediately.
- **Windows Integration**: System tray icon, floating always-on-top HUD toggle, global **`Ctrl + Alt + F`** show/hide hotkey, and portable windowless launcher (`Launch-Freefall.vbs`).
- **Safe Key Storage**: API keys are stored locally in `~/.config/freefall/win_gui.json` (never committed to git) or read from OS environment variables (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`).

## Quick Start (Windows)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[voice]" PySide6
```

Then double-click **`Launch-Freefall.vbs`** (no console window) or run **`Launch-Freefall.bat`**.
