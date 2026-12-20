"""Asyncio background engine, voice recorder, and provider tester for Freefall Windows GUI."""

from __future__ import annotations

import asyncio
import math
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from .. import __version__
from ..commands import Command, describe_command
from ..config import Config, load_config
from ..safety.gate import Verdict
from .settings_store import WinGuiSettings


class _GuiPrinter:
    """Drop-in replacement for freefall.brain.Printer that forwards lines to Qt signals."""

    def __init__(self, clock: Any, emit_fn: Any) -> None:
        self.clock = clock
        self._emit = emit_fn

    def __call__(self, msg: str) -> None:
        t = self.clock.now()
        level = "info"
        low = msg.lower()
        if "kill switch" in low or "error" in low or "failed" in low or "refus" in low:
            level = "error"
        elif "warning" in low or "confirm" in low or "would ask" in low:
            level = "warn"
        elif msg.startswith("say:") or msg.startswith("result: done"):
            level = "success"
        elif msg.startswith("cmd ") or msg.startswith("turn "):
            level = "action"
        self._emit(f"{t:6.2f}s", level, msg)

    def raw(self, msg: str) -> None:
        self._emit("", "muted", msg)


class VoiceRecorder(QObject):
    """Records 16 kHz mono PCM16 audio via sounddevice with live RMS level updates."""

    level_changed = Signal(float)  # 0.0 .. 1.0
    error_occurred = Signal(str)

    SAMPLE_RATE = 16000

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._stream: Any = None
        self._chunks: list[bytes] = []
        self._lock = threading.Lock()
        self._recording = False

    @property
    def is_recording(self) -> bool:
        return self._recording

    def start(self) -> bool:
        if self._recording:
            return True
        try:
            import sounddevice as sd
        except Exception as exc:
            self.error_occurred.emit(f"sounddevice yüklenemedi: {exc}")
            return False

        with self._lock:
            self._chunks = []

        def _callback(indata: Any, frames: int, time_info: Any, status: Any) -> None:
            raw = bytes(indata)
            with self._lock:
                self._chunks.append(raw)
            # Compute normalized RMS for visual level meter
            count = len(raw) // 2
            if count > 0:
                samples = struct.unpack(f"<{count}h", raw)
                sq = sum(s * s for s in samples) / count
                rms = math.sqrt(sq) / 32768.0
                level = min(1.0, rms * 6.5)
                self.level_changed.emit(level)

        try:
            self._stream = sd.RawInputStream(
                samplerate=self.SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=1024,
                callback=_callback,
            )
            self._stream.start()
            self._recording = True
            return True
        except Exception as exc:
            self._stream = None
            self._recording = False
            self.error_occurred.emit(f"Mikrofon açılamadı: {exc}")
            return False

    def stop(self) -> bytes:
        if not self._recording:
            return b""
        self._recording = False
        try:
            if self._stream is not None:
                self._stream.stop()
                self._stream.close()
        except Exception:
            pass
        finally:
            self._stream = None
        self.level_changed.emit(0.0)
        with self._lock:
            pcm = b"".join(self._chunks)
            self._chunks = []
        return pcm


class FreefallEngine(QObject):
    """Runs Freefall tasks, STT transcription, and provider pings in a background thread."""

    status_changed = Signal(str, str)  # (state_key, human_label)
    log_line = Signal(str, str, str)  # (timestamp, level, message)
    task_finished = Signal(str, str, int, int)  # (status, summary, turns, commands)
    confirm_requested = Signal(str, str, str, object)  # (cmd_desc, reason, risk_text, result_box)
    transcript_ready = Signal(str)
    transcript_failed = Signal(str)
    provider_tested = Signal(str, bool, str)  # (vendor, ok, detail)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread: threading.Thread | None = None
        self._killswitch: Any = None
        self._running = False
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def _build_config(self, settings: WinGuiSettings) -> Config:
        settings.apply_env()
        overrides: dict[str, Any] = {
            "provider": settings.active_provider_spec(),
            "decider": settings.effective_decider_spec(),
            "stt": settings.effective_stt_spec(),
            "stt_language": settings.stt_language,
            "fps": settings.fps,
            "max_turns": settings.max_turns,
            "display": settings.display_index,
        }
        cfg = load_config(None, overrides)
        cfg.confirmations = settings.confirmations
        return cfg

    def run_task(self, task_text: str, settings: WinGuiSettings) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True

        def _worker() -> None:
            try:
                asyncio.run(self._run_task_async(task_text, settings))
            except Exception as exc:
                self.log_line.emit("", "error", f"Beklenmeyen hata: {exc}")
                self.status_changed.emit("error", "Hata")
                self.task_finished.emit("error", str(exc), 0, 0)
            finally:
                with self._lock:
                    self._running = False
                    self._killswitch = None

        self._thread = threading.Thread(target=_worker, name="freefall-engine", daemon=True)
        self._thread.start()
        return True

    def stop_task(self, reason: str = "Kullanıcı durdurdu") -> None:
        with self._lock:
            ks = self._killswitch
        if ks is not None:
            try:
                ks.trigger(reason)
                self.log_line.emit("", "error", f"DURDURULDU: {reason}")
                self.status_changed.emit("stopping", "Durduruluyor...")
            except Exception:
                pass

    async def _run_task_async(self, task_text: str, settings: WinGuiSettings) -> None:
        from ..act.backend import make_input_backend
        from ..act.executor import Executor
        from ..act.focus import make_front_app
        from ..act.interrupt import UserInputMonitor
        from ..brain import Brain, BrainConfig
        from ..capture.backends import make_backend
        from ..capture.capturer import Capturer
        from ..capture.displays import cursor_position, pick_display
        from ..capture.gate import ChangeGate
        from ..capture.ring import FrameRing
        from ..cli import _vendor_has_key, watch_user_input
        from ..clock import SessionClock
        from ..decide import get_decider
        from ..providers import get_provider
        from ..providers._http import aclose_all
        from ..safety import KillSwitch, SafetyGate
        from ..tasks import TaskStore
        from ..telemetry import Telemetry

        self.status_changed.emit("starting", "Başlatılıyor...")
        cfg = self._build_config(settings)
        live = bool(settings.live_mode)
        clock = SessionClock()
        out = _GuiPrinter(clock, self.log_line.emit)
        tele = Telemetry(cfg.runs_dir, clock)

        mode_label = "LIVE (Gerçek Kontrol)" if live else "DRY-RUN (Güvenli Önizleme)"
        out(f"Freefall {__version__} | {mode_label} | {cfg.provider}")

        try:
            provider = get_provider(cfg.provider, cfg)
        except Exception as exc:
            out(f"Provider başlatılamadı: {exc}")
            tele.close()
            self.status_changed.emit("error", "Provider Hatası")
            self.task_finished.emit("error", str(exc), 0, 0)
            return

        decider_spec = cfg.decider
        if not _vendor_has_key(cfg, decider_spec):
            decider_spec = "local"
        decider = get_decider(decider_spec, cfg)
        out(f"Model: {provider.name} | Güvenlik kontrolü: {getattr(decider, 'name', decider_spec)}")

        try:
            display = pick_display(cfg.display)
            backend = make_backend("auto", cfg.exclude_bundle_ids)
        except Exception as exc:
            out(f"Ekran yakalama başlatılamadı: {exc}")
            tele.close()
            self.status_changed.emit("error", "Ekran Hatası")
            self.task_finished.emit("error", str(exc), 0, 0)
            return

        killswitch = KillSwitch()
        with self._lock:
            self._killswitch = killswitch

        exec_backend = make_input_backend(live)
        executor = Executor(exec_backend, clock, killswitch, live=live)
        loop = asyncio.get_running_loop()

        def capture_lost() -> None:
            killswitch.trigger("Ekran yakalama kesildi")
            loop.call_soon_threadsafe(executor.release_all)

        ring = FrameRing(cfg.ring_size)
        capturer = Capturer(
            backend,
            display,
            clock,
            ring,
            fps=cfg.fps,
            max_edge=cfg.max_edge,
            jpeg_quality=cfg.jpeg_quality,
            gate=ChangeGate(cfg.change_threshold, cfg.heartbeat_s),
            on_capture_lost=capture_lost,
        )
        out(f"Ekran: #{display.display_id} ({display.width_pt:.0f}x{display.height_pt:.0f} px @{display.scale:g}x)")
        capturer.start()

        async def gui_confirm(cmd: Command, verdict: Verdict) -> bool:
            done_event = threading.Event()
            box: dict[str, Any] = {"event": done_event, "approved": False}
            cmd_desc = describe_command(cmd)
            reason = verdict.reason or "Riskli işlem tespit edildi."
            risk_text = f"{verdict.risk:.2f}" if verdict.risk is not None else "—"
            self.status_changed.emit("confirm", "Onay Bekleniyor...")
            self.confirm_requested.emit(cmd_desc, reason, risk_text, box)
            await asyncio.to_thread(done_event.wait)
            approved = bool(box.get("approved", False))
            self.status_changed.emit("running", "Çalışıyor...")
            out(f"Onay sonucu: {'İZİN VERİLDİ' if approved else 'REDDEDİLDİ'} ({cmd_desc})")
            return approved

        gate = SafetyGate(
            decider,
            threshold=cfg.risk_threshold,
            timeout_s=cfg.risk_timeout_s,
            mode=cfg.risk_check,
            confirm=gui_confirm,
            live=live,
            confirmations=cfg.confirmations,
            fast_path=cfg.risk_fast_path,
        )
        tasks = TaskStore(Path(cfg.data_dir) / "tasks.sqlite", session=tele.session_id)

        brain = Brain(
            provider=provider,
            decider=decider,
            ring=ring,
            executor=executor,
            gate=gate,
            clock=clock,
            telemetry=tele,
            tasks=tasks,
            killswitch=killswitch,
            printer=out,  # type: ignore[arg-type]
            cursor=cursor_position,
            ax_chain=None if sys.platform == "win32" else None,
            front_app=make_front_app() if live else None,
            config=BrainConfig(
                max_turns=cfg.turns_for("drive" if live else "dry-run"),
                max_seconds=cfg.max_seconds,
                max_tokens=cfg.max_tokens,
                frames_per_turn=cfg.frames_per_turn,
                app_response_timeout_s=cfg.app_response_timeout_s,
                coordinate_space=cfg.coordinate_space,
                language=cfg.stt_language,
                dry_run=not live,
                show_events=True,
            ),
        )

        monitor = None
        try:
            monitor = UserInputMonitor(
                killswitch,
                on_user_input=None,
                on_kill=lambda: loop.call_soon_threadsafe(out, "KILL SWITCH: Esc x2 algılandı, durduruluyor!"),
            ).start()
            brain.user_idle = monitor.idle_for
            if monitor.error:
                out(f"Uyarı: Input monitor başlatılamadı ({monitor.error})")
            else:
                out("Acil durdurma aktif: 1 saniye içinde 2 kez Esc'ye basarsan her şey durur.")
        except Exception as exc:
            out(f"Uyarı: Input monitor kullanılamıyor ({exc})")

        # Clear stale queued/active tasks from earlier runs so they never bleed into this command
        try:
            for old in tasks.list():
                if old.status in {"queued", "active"}:
                    tasks.cancel(old.id)
        except Exception:
            pass
        request = tasks.add(task_text, activate=True)
        brain.note_task_id = request.id
        out(f"Görev: {task_text}")
        self.status_changed.emit("running", "Çalışıyor...")

        try:
            result = await brain.run(task_text)
            # Auto-fallback across Gemini free-tier models on 429 quota / 503 high demand
            if (
                settings.active_vendor == "gemini"
                and result.status == "error"
                and result.commands == 0
                and any(k in (result.error or "").lower() for k in ("429", "quota", "503", "high demand"))
            ):
                fallbacks = [
                    "gemini:gemini-3-flash-preview",
                    "gemini:gemini-3.1-flash-lite",
                    "gemini:gemini-3.8-flash",
                    "gemini:gemini-4-helium",
                ]
                for fb in fallbacks:
                    if fb == cfg.provider or killswitch.stopped:
                        continue
                    out(f"Kota/yoğunluk nedeniyle otomatik yedek modele geçiliyor: {fb}")
                    brain.provider = get_provider(fb, cfg)
                    result = await brain.run(task_text)
                    if result.status != "error" or not any(
                        k in (result.error or "").lower() for k in ("429", "quota", "503", "high demand")
                    ):
                        break
            if result.status == "done" and (rec := tasks.get(request.id)) and rec.status != "done":
                tasks.done(request.id)
        finally:
            executor.release_all()
            capturer.stop()
            if monitor is not None:
                monitor.stop()
            await aclose_all()
            tele.close()
            tasks.close()

        summary = result.summary or result.error or ""
        out(f"Sonuç: {result.status} ({result.turns} tur, {result.commands} komut)" + (f" — {summary}" if summary else ""))
        state = "idle" if result.status in {"done", "asked", "unverified", "max_turns"} else "error"
        label = "Tamamlandı" if state == "idle" else f"Bitti ({result.status})"
        self.status_changed.emit(state, label)
        self.task_finished.emit(result.status, summary, result.turns, result.commands)

    def transcribe_audio(self, pcm: bytes, sample_rate: int, settings: WinGuiSettings) -> None:
        def _worker() -> None:
            try:
                text = asyncio.run(self._transcribe_async(pcm, sample_rate, settings))
                if text and text.strip():
                    self.transcript_ready.emit(text.strip())
                else:
                    self.transcript_failed.emit("Konuşma algılanamadı, tekrar deneyin.")
            except Exception as exc:
                self.transcript_failed.emit(f"Ses çözümlenemedi: {exc}")

        threading.Thread(target=_worker, name="freefall-stt", daemon=True).start()

    async def _transcribe_async(self, pcm: bytes, sample_rate: int, settings: WinGuiSettings) -> str:
        from ..audio.stt import get_stt
        from ..providers._http import aclose_all

        cfg = self._build_config(settings)
        stt_spec = cfg.stt
        if stt_spec == "off":
            raise RuntimeError("Ses tanıma (STT) için Ayarlar'dan Gemini veya OpenAI API anahtarı ekleyin.")
        stt = get_stt(stt_spec, cfg)
        try:
            return await stt.transcribe(pcm, sample_rate)
        finally:
            await aclose_all()

    def test_provider(self, vendor: str, settings: WinGuiSettings) -> None:
        def _worker() -> None:
            try:
                ok, detail = asyncio.run(self._test_provider_async(vendor, settings))
                self.provider_tested.emit(vendor, ok, detail)
            except Exception as exc:
                self.provider_tested.emit(vendor, False, str(exc))

        threading.Thread(target=_worker, name=f"freefall-ping-{vendor}", daemon=True).start()

    async def _test_provider_async(self, vendor: str, settings: WinGuiSettings) -> tuple[bool, str]:
        from ..cli import _ping
        from ..providers._http import aclose_all
        from .settings_store import PROVIDER_MODELS

        settings.apply_env()
        cfg = self._build_config(settings)
        spec = settings.models.get(vendor, "").strip()
        if not spec:
            return False, "Model seçilmedi."
        if vendor != "demo" and not settings.effective_key(vendor):
            return False, "API anahtarı girilmemiş."

        candidates = [spec] + [m for m in PROVIDER_MODELS.get(vendor, []) if m != spec]
        last_detail = ""
        try:
            for cand in candidates:
                t0 = time.perf_counter()
                ok, detail = await _ping(cand, cfg)
                ms = int((time.perf_counter() - t0) * 1000)
                if ok:
                    if cand != spec:
                        return True, f"Başarılı ({cand}, {ms} ms)"
                    return True, f"Bağlantı başarılı ({ms} ms)"
                last_detail = detail
                low = detail.lower()
                # Only try fallback models on model-not-found / 404
                if "404" in low or "model_not_found" in low or "no longer available" in low:
                    continue
                if "429" in low or "insufficient_quota" in low or "quota" in low:
                    return False, "Bakiye/kota yok (429) — hesapta API kredisi gerekli"
                if "401" in low or "invalid_api_key" in low or "unauthorized" in low:
                    return False, "API anahtarı geçersiz (401)"
                break
            return False, last_detail
        finally:
            await aclose_all()
