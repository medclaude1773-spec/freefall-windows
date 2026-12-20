"""Persistent settings and API key management for the Freefall Windows GUI.

Stores GUI preferences and optional API keys under ~/.config/freefall/win_gui.json
(never inside the git repository) and applies keys to the current process environment
so Freefall's native Config and providers pick them up seamlessly.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SETTINGS_DIR = Path.home() / ".config" / "freefall"
SETTINGS_FILE = SETTINGS_DIR / "win_gui.json"

PROVIDER_MODELS: dict[str, list[str]] = {
    "openai": [
        "openai:gpt-4o-mini",
        "openai:gpt-4o",
        "openai:gpt-4.1-mini",
        "openai:gpt-4.1",
        "openai:gpt-5.4",
    ],
    "anthropic": [
        "anthropic:claude-sonnet-4-6",
        "anthropic:claude-opus-4-6",
        "anthropic:claude-haiku-4-5",
        "anthropic:claude-haiku-5-5",
    ],
    "gemini": [
        "gemini:gemini-4-helium",
        "gemini:gemini-4-hydrogen",
        "gemini:gemini-4-neon",
        "gemini:gemini-3.8-flash",
        "gemini:gemini-3-flash-preview",
        "gemini:gemini-3.1-flash-lite",
    ],
    "demo": [
        "fake:demo",
    ],
}

PROVIDER_LABELS: dict[str, str] = {
    "openai": "OpenAI",
    "anthropic": "Claude (Anthropic)",
    "gemini": "Google Gemini",
    "demo": "Demo (Offline)",
}

KEY_ENV_MAP: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}

STT_OPTIONS: list[tuple[str, str]] = [
    ("auto", "Otomatik (Gemini veya OpenAI anahtarına göre)"),
    ("gemini:gemini-3.1-flash-lite", "Google Gemini (gemini-3.1-flash-lite)"),
    ("openai:gpt-4o-mini-transcribe", "OpenAI Whisper (gpt-4o-mini-transcribe)"),
    ("off", "Kapalı (Sadece metin)"),
]

LANGUAGE_OPTIONS: list[tuple[str, str]] = [
    ("tr", "Türkçe (tr)"),
    ("en", "English (en)"),
    ("", "Otomatik Algıla (auto)"),
]


@dataclass
class WinGuiSettings:
    # Active provider group ("openai" | "anthropic" | "gemini" | "demo")
    active_vendor: str = "gemini"
    # Selected full model spec per vendor
    models: dict[str, str] = field(
        default_factory=lambda: {
            "openai": "openai:gpt-4o-mini",
            "anthropic": "anthropic:claude-sonnet-4-6",
            "gemini": "gemini:gemini-4-helium",
            "demo": "fake:demo",
        }
    )
    # Saved API keys (optional; falls back to OS environment variables if empty)
    api_keys: dict[str, str] = field(
        default_factory=lambda: {
            "openai": "",
            "anthropic": "",
            "gemini": "",
        }
    )
    # Execution mode: False = dry-run (safe preview), True = live mouse/keyboard control
    live_mode: bool = False
    confirmations: bool = True
    # Voice & STT
    stt_spec: str = "auto"
    stt_language: str = "tr"
    auto_run_voice: bool = True
    # Capture & loop tuning
    display_index: int = 0
    fps: float = 4.0
    max_turns: int = 20
    # Window behavior
    always_on_top: bool = True
    minimize_to_tray: bool = True
    show_log: bool = True

    def active_provider_spec(self) -> str:
        vendor = self.active_vendor
        spec = self.models.get(vendor, "").strip()
        if spec:
            return spec
        defaults = PROVIDER_MODELS.get(vendor)
        return defaults[0] if defaults else "fake:demo"

    def effective_key(self, vendor: str) -> str:
        saved = self.api_keys.get(vendor, "").strip()
        if saved:
            return saved
        env_name = KEY_ENV_MAP.get(vendor)
        if env_name:
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        # Alternate env names supported by Freefall
        if vendor == "anthropic":
            return os.environ.get("CLAUDE_API_KEY", "").strip()
        if vendor == "gemini":
            return os.environ.get("GOOGLE_API_KEY", "").strip()
        return ""

    def key_source(self, vendor: str) -> str:
        if self.api_keys.get(vendor, "").strip():
            return "saved"
        if self.effective_key(vendor):
            return "env"
        return "missing"

    def effective_stt_spec(self) -> str:
        if self.stt_spec and self.stt_spec != "auto":
            return self.stt_spec
        # Prefer the active vendor if it supports STT and has a key
        if self.active_vendor == "gemini" and self.effective_key("gemini"):
            return "gemini:gemini-3.1-flash-lite"
        if self.active_vendor == "openai" and self.effective_key("openai"):
            return "openai:gpt-4o-mini-transcribe"
        # Otherwise fall back to whichever STT-capable vendor has a key
        if self.effective_key("gemini"):
            return "gemini:gemini-3.1-flash-lite"
        if self.effective_key("openai"):
            return "openai:gpt-4o-mini-transcribe"
        return "off"

    def effective_decider_spec(self) -> str:
        # Use a fast hosted safety decider if key is present; otherwise offline local decider
        if self.active_vendor == "gemini" and self.effective_key("gemini"):
            return "gemini-decision"
        if self.effective_key("openai"):
            return "openai:gpt-4o-mini"
        return "local"

    def apply_env(self) -> None:
        """Apply saved API keys into the process environment for Freefall providers."""
        for vendor, env_name in KEY_ENV_MAP.items():
            saved = self.api_keys.get(vendor, "").strip()
            if saved:
                os.environ[env_name] = saved


def load_settings() -> WinGuiSettings:
    if not SETTINGS_FILE.exists():
        s = WinGuiSettings()
        s.apply_env()
        return s
    try:
        raw: dict[str, Any] = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        s = WinGuiSettings()
        s.apply_env()
        return s

    defaults = WinGuiSettings()
    models = dict(defaults.models)
    if isinstance(raw.get("models"), dict):
        models.update({str(k): str(v) for k, v in raw["models"].items()})

    api_keys = dict(defaults.api_keys)
    if isinstance(raw.get("api_keys"), dict):
        api_keys.update({str(k): str(v) for k, v in raw["api_keys"].items()})

    s = WinGuiSettings(
        active_vendor=str(raw.get("active_vendor", defaults.active_vendor)),
        models=models,
        api_keys=api_keys,
        live_mode=bool(raw.get("live_mode", defaults.live_mode)),
        confirmations=bool(raw.get("confirmations", defaults.confirmations)),
        stt_spec=str(raw.get("stt_spec", defaults.stt_spec)),
        stt_language=str(raw.get("stt_language", defaults.stt_language)),
        auto_run_voice=bool(raw.get("auto_run_voice", defaults.auto_run_voice)),
        display_index=int(raw.get("display_index", defaults.display_index)),
        fps=float(raw.get("fps", defaults.fps)),
        max_turns=int(raw.get("max_turns", defaults.max_turns)),
        always_on_top=bool(raw.get("always_on_top", defaults.always_on_top)),
        minimize_to_tray=bool(raw.get("minimize_to_tray", defaults.minimize_to_tray)),
        show_log=bool(raw.get("show_log", defaults.show_log)),
    )
    s.apply_env()
    return s


def save_settings(settings: WinGuiSettings) -> None:
    SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
    data = asdict(settings)
    SETTINGS_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    settings.apply_env()
