"""Always-on Gemini Live voice + screen agent for Freefall Windows GUI.

Streams microphone audio (24 kHz PCM16) and screen frames (~1 fps) to Gemini Live
(`gemini-live-1`), plays back spoken responses over the speakers, and executes
`act` tool calls in real time while continuing to listen.
"""

from __future__ import annotations

import asyncio
import base64
import math
import struct
import threading
from contextlib import asynccontextmanager
from typing import Any

from PySide6.QtCore import QObject, Signal

from ..commands import Command, describe_command, parse_line
from ..config import load_config
from ..safety.gate import Verdict
from .settings_store import WinGuiSettings


class _WinLiveSession:
    """Lightweight Session adapter matching the interface expected by LiveAgent."""

    def __init__(
        self,
        *,
        clock: Any,
        ring: Any,
        executor: Any,
        gate: Any,
        live_mode: bool,
        on_log: Any,
        on_audio_out: Any,
        on_stop_cb: Any,
        on_delegate: Any,
    ) -> None:
        self.clock = clock
        self.ring = ring
        self.executor = executor
        self.gate = gate
        self.live_mode = live_mode
        self._on_log = on_log
        self._on_audio_out = on_audio_out
        self._on_stop_cb = on_stop_cb
        self._on_delegate = on_delegate
        self.live: Any = None
        self.job: Any = None
        self._turn_lock = asyncio.Lock()

    def describe(self) -> str:
        return "Windows Live session"

    @asynccontextmanager
    async def live_turn(self):
        async with self._turn_lock:
            yield

    async def emit(self, kind: str, **data: Any) -> None:
        if kind == "live.audio":
            b64 = data.get("pcm", "")
            if b64:
                try:
                    self._on_audio_out(base64.b64decode(b64))
                except Exception:
                    pass
        elif kind == "live.transcript":
            who = data.get("who", "")
            text = (data.get("text") or "").strip()
            final = data.get("final", False)
            if text and final:
                prefix = "Sen" if who == "user" else "Freefall"
                lvl = "info" if who == "user" else "success"
                self._on_log(f"{self.clock.now():6.2f}s", lvl, f"[{prefix}] {text}")
        elif kind == "say":
            text = (data.get("text") or "").strip()
            if text:
                self._on_log(f"{self.clock.now():6.2f}s", "success", f"Freefall: {text}")
        elif kind == "live.error":
            self._on_log(f"{self.clock.now():6.2f}s", "error", f"Canlı mod hatası: {data.get('error', '')}")
        elif kind == "live.barge_in":
            self._on_log(f"{self.clock.now():6.2f}s", "warn", "Konuşma algılandı — önceki işlem durduruldu.")

    async def live_act(self, lines: list[str]) -> list[str]:
        results: list[str] = []
        frame = self.ring.latest()
        for raw in lines:
            parsed = parse_line(raw)
            if not isinstance(parsed, Command):
                msg = f"{raw} (error: {getattr(parsed, 'reason', 'geçersiz komut')})"
                self._on_log(f"{self.clock.now():6.2f}s", "warn", f"  {msg}")
                results.append(msg)
                continue

            verdict = await self.gate.check(parsed, frame=frame)
            if verdict.action == "deny":
                msg = f"{raw} (denied: {verdict.reason})"
                self._on_log(f"{self.clock.now():6.2f}s", "error", f"  {msg}")
                results.append(msg)
                break
            if verdict.action == "confirm" and self.live_mode:
                approved = await self.gate.ask(parsed, verdict)
                if not approved:
                    msg = f"{raw} (denied: kullanıcı onaylamadı)"
                    self._on_log(f"{self.clock.now():6.2f}s", "warn", f"  {msg}")
                    results.append(msg)
                    break

            if not self.live_mode:
                self._on_log(f"{self.clock.now():6.2f}s", "action", f"  [dry-run] {raw}")
                results.append(f"{raw} (ok)")
                continue

            try:
                res = await asyncio.to_thread(self.executor.execute, parsed, frame)
                if res.ok:
                    self._on_log(f"{self.clock.now():6.2f}s", "action", f"  ✓ {raw}")
                    results.append(f"{raw} (ok)")
                else:
                    msg = f"{raw} (error: {res.error or 'başarısız'})"
                    self._on_log(f"{self.clock.now():6.2f}s", "error", f"  {msg}")
                    results.append(msg)
            except Exception as exc:
                msg = f"{raw} (error: {exc})"
                self._on_log(f"{self.clock.now():6.2f}s", "error", f"  {msg}")
                results.append(msg)
        return results

    async def live_stop(self, notify: bool = True, *, disconnected: bool = False) -> None:
        agent, self.live = self.live, None
        if agent is not None:
            try:
                await agent.close()
            except Exception:
                pass
        if disconnected:
            self._on_log(f"{self.clock.now():6.2f}s", "warn", "Canlı bağlantı koptu.")
        self._on_stop_cb()


class LiveVoiceEngine(QObject):
    """Runs Freefall's continuous Gemini Live session (listen + speak + act simultaneously)."""

    status_changed = Signal(str, str)
    log_line = Signal(str, str, str)
    level_changed = Signal(float)
    confirm_requested = Signal(str, str, str, object)
    stopped = Signal()

    MIC_RATE = 24_000
    OUT_RATE = 24_000

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._running = False
        self._lock = threading.Lock()
        self._stop_event: asyncio.Event | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._killswitch: Any = None

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self, settings: WinGuiSettings) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True

        def _worker() -> None:
            try:
                asyncio.run(self._run_async(settings))
            except Exception as exc:
                self.log_line.emit("", "error", f"Canlı mod başlatılamadı: {exc}")
                self.status_changed.emit("error", "Canlı Mod Hatası")
            finally:
                with self._lock:
                    self._running = False
                    self._loop = None
                    self._stop_event = None
                    self._killswitch = None
                self.level_changed.emit(0.0)
                self.status_changed.emit("idle", "Hazır")
                self.stopped.emit()

        threading.Thread(target=_worker, name="freefall-live", daemon=True).start()
        return True

    def stop(self, reason: str = "Canlı mod durduruldu") -> None:
        with self._lock:
            ks = self._killswitch
            loop = self._loop
            ev = self._stop_event
        if ks is not None:
            try:
                ks.trigger(reason)
            except Exception:
                pass
        if loop is not None and ev is not None:
            try:
                loop.call_soon_threadsafe(ev.set)
            except Exception:
                pass

    async def _run_async(self, settings: WinGuiSettings) -> None:
        import sounddevice as sd

        from ..act.backend import make_input_backend
        from ..act.executor import Executor
        from ..act.interrupt import UserInputMonitor
        from ..capture.backends import make_backend
        from ..capture.capturer import Capturer
        from ..capture.displays import pick_display
        from ..capture.gate import ChangeGate
        from ..capture.ring import FrameRing
        from ..clock import SessionClock
        from ..decide import get_decider
        from ..elements import ElementStore
        from ..live.agent import LiveAgent
        from ..live.gemini import GeminiLiveBackend
        from ..live.resolve import ProviderGrounder, Resolver
        from ..providers._http import aclose_all
        from ..safety import KillSwitch, SafetyGate

        settings.apply_env()
        gemini_key = settings.effective_key("gemini")
        if not gemini_key:
            self.log_line.emit("", "error", "Canlı Ses modu için Google Gemini API anahtarı gerekli.")
            return

        loop = asyncio.get_running_loop()
        stop_event = asyncio.Event()
        with self._lock:
            self._loop = loop
            self._stop_event = stop_event

        self.status_changed.emit("starting", "Canlı Ses bağlanıyor...")
        self.log_line.emit("", "info", "Canlı Ses (Gemini Live) başlatılıyor — hem dinleyip hem işlem yapabilir...")

        cfg = load_config(
            None,
            {
                "provider": settings.models.get("gemini", "gemini:gemini-4-helium"),
                "display": settings.display_index,
                "fps": 1.0,
            },
        )
        live_mode = bool(settings.live_mode)
        clock = SessionClock()
        killswitch = KillSwitch()
        with self._lock:
            self._killswitch = killswitch

        display = pick_display(cfg.display)
        cap_backend = make_backend("auto", cfg.exclude_bundle_ids)
        ring = FrameRing(cfg.ring_size)
        capturer = Capturer(
            cap_backend,
            display,
            clock,
            ring,
            fps=1.0,
            max_edge=cfg.max_edge,
            jpeg_quality=cfg.jpeg_quality,
            gate=ChangeGate(cfg.change_threshold, 1.0),
        )
        capturer.start()

        exec_backend = make_input_backend(live_mode)
        executor = Executor(exec_backend, clock, killswitch, live=live_mode)
        decider = get_decider("local", cfg)

        async def gui_confirm(cmd: Command, verdict: Verdict) -> bool:
            done = threading.Event()
            box: dict[str, Any] = {"event": done, "approved": False}
            self.confirm_requested.emit(
                describe_command(cmd),
                verdict.reason or "Riskli işlem tespit edildi.",
                f"{verdict.risk:.2f}" if verdict.risk is not None else "—",
                box,
            )
            await asyncio.to_thread(done.wait)
            return bool(box.get("approved", False))

        gate = SafetyGate(
            decider,
            threshold=cfg.risk_threshold,
            timeout_s=cfg.risk_timeout_s,
            mode=cfg.risk_check,
            confirm=gui_confirm,
            live=live_mode,
            confirmations=settings.confirmations,
            fast_path=cfg.risk_fast_path,
        )

        # Speaker output stream (24 kHz PCM16 mono)
        out_stream = None
        try:
            out_stream = sd.RawOutputStream(samplerate=self.OUT_RATE, channels=1, dtype="int16")
            out_stream.start()
        except Exception as exc:
            self.log_line.emit("", "warn", f"Hoparlör çıkışı açılamadı (sadece metin gösterilecek): {exc}")

        def _play_audio(pcm: bytes) -> None:
            if out_stream is not None and pcm:
                try:
                    out_stream.write(pcm)
                except Exception:
                    pass

        session = _WinLiveSession(
            clock=clock,
            ring=ring,
            executor=executor,
            gate=gate,
            live_mode=live_mode,
            on_log=self.log_line.emit,
            on_audio_out=_play_audio,
            on_stop_cb=lambda: loop.call_soon_threadsafe(stop_event.set),
            on_delegate=None,
        )

        grounder = ProviderGrounder(settings.models.get("gemini", "gemini:gemini-4-helium"), cfg)
        resolver = Resolver(None, grounder, ring.latest, elements=ElementStore(), ring=ring)
        backend = GeminiLiveBackend(model="gemini-live-1", api_key=gemini_key)
        agent = LiveAgent(session, backend, resolver, decider, speak=(out_stream is not None))
        session.live = agent

        monitor = None
        try:
            monitor = UserInputMonitor(
                killswitch,
                on_kill=lambda: (
                    loop.call_soon_threadsafe(self.log_line.emit, "", "error", "KILL SWITCH: Esc x2 — Canlı mod durduruluyor!"),
                    loop.call_soon_threadsafe(stop_event.set),
                ),
            ).start()
        except Exception:
            pass

        in_stream = None
        try:
            await agent.start()
            self.status_changed.emit("listening", "🔴 Canlı Dinliyor (Hem Dinle Hem Yap)")
            self.log_line.emit(
                "",
                "success",
                "Canlı Ses AKTİF! Şimdi normal konuşabilirsin — Freefall seni dinlerken ekranı görür, "
                "hemen harekete geçer ve sesli yanıt verir. Durdurmak için 'dur/stop' de veya Esc x2 bas.",
            )

            def _mic_cb(indata: Any, frames: int, time_info: Any, status: Any) -> None:
                raw = bytes(indata)
                loop.call_soon_threadsafe(agent.feed_audio, raw)
                cnt = len(raw) // 2
                if cnt > 0:
                    samples = struct.unpack(f"<{cnt}h", raw)
                    rms = math.sqrt(sum(x * x for x in samples) / cnt) / 32768.0
                    self.level_changed.emit(min(1.0, rms * 6.5))

            in_stream = sd.RawInputStream(
                samplerate=self.MIC_RATE,
                channels=1,
                dtype="int16",
                blocksize=1200,
                callback=_mic_cb,
            )
            in_stream.start()
            await stop_event.wait()
        finally:
            if in_stream is not None:
                try:
                    in_stream.stop()
                    in_stream.close()
                except Exception:
                    pass
            if out_stream is not None:
                try:
                    out_stream.stop()
                    out_stream.close()
                except Exception:
                    pass
            await session.live_stop(notify=False)
            executor.release_all()
            capturer.stop()
            if monitor is not None:
                monitor.stop()
            await aclose_all()
            self.log_line.emit("", "info", "Canlı Ses modu kapatıldı.")
