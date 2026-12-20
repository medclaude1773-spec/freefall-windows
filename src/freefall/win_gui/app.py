"""Main PySide6 Windows Desktop Application for Freefall."""

from __future__ import annotations

import ctypes
import html
import sys
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSystemTrayIcon,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from .dialogs import ConfirmActionDialog, SettingsDialog
from .engine import FreefallEngine, VoiceRecorder
from .live_engine import LiveVoiceEngine
from .settings_store import (
    PROVIDER_LABELS,
    WinGuiSettings,
    load_settings,
    save_settings,
)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
VK_F = 0x46
HOTKEY_ID = 0x4646  # 'FF'


DARK_QSS = """
QMainWindow, QDialog {
    background-color: #0b1120;
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QWidget {
    color: #e2e8f0;
    font-family: "Segoe UI", sans-serif;
}
QFrame#topBar, QFrame#commandCard, QFrame#settingsCard, QFrame#confirmCard {
    background-color: #131c31;
    border: 1px solid #1e293b;
    border-radius: 12px;
}
QLabel#brandTitle {
    font-size: 16px;
    font-weight: 700;
    color: #f8fafc;
}
QLabel#versionBadge {
    background-color: #1e293b;
    color: #94a3b8;
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 11px;
    font-weight: 600;
}
QLabel#mutedLabel {
    color: #94a3b8;
    font-size: 12px;
}
QLabel#confirmHeader {
    font-size: 15px;
    font-weight: 700;
    color: #fbbf24;
}
QLabel#statusOk {
    color: #34d399;
    font-weight: 600;
    font-size: 12px;
}
QLabel#statusWarn {
    color: #fbbf24;
    font-weight: 600;
    font-size: 12px;
}
QLabel#statusErr {
    color: #f87171;
    font-weight: 600;
    font-size: 12px;
}
QLabel#statusPill {
    background-color: #1e293b;
    color: #e2e8f0;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 600;
}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0f172a;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 7px 10px;
    color: #f8fafc;
    selection-background-color: #3b82f6;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #38bdf8;
}
QLineEdit#commandInput {
    font-size: 14px;
    padding: 10px 12px;
    border-radius: 10px;
}
QPushButton {
    background-color: #1e293b;
    border: 1px solid #334155;
    border-radius: 8px;
    padding: 7px 12px;
    color: #e2e8f0;
    font-weight: 600;
}
QPushButton:hover {
    background-color: #273549;
    border-color: #475569;
}
QPushButton:pressed {
    background-color: #0f172a;
}
QPushButton#primaryBtn {
    background-color: #2563eb;
    border: 1px solid #3b82f6;
    color: #ffffff;
}
QPushButton#primaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#dangerBtn {
    background-color: #dc2626;
    border: 1px solid #ef4444;
    color: #ffffff;
}
QPushButton#dangerBtn:hover {
    background-color: #b91c1c;
}
QPushButton#micBtn {
    background-color: #1e293b;
    border: 1px solid #38bdf8;
    color: #38bdf8;
}
QPushButton#micBtn:checked {
    background-color: #be123c;
    border: 1px solid #fb7185;
    color: #ffffff;
}
QPushButton#modeDryBtn {
    background-color: #1e293b;
    border: 1px solid #f59e0b;
    color: #fbbf24;
}
QPushButton#modeLiveBtn {
    background-color: #064e3b;
    border: 1px solid #10b981;
    color: #34d399;
}
QPushButton#chipBtn {
    background-color: #131c31;
    border: 1px solid #263449;
    border-radius: 14px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 500;
    color: #94a3b8;
}
QPushButton#chipBtn:hover {
    color: #f8fafc;
    border-color: #38bdf8;
}
QTextEdit#logView {
    background-color: #090e1a;
    border: 1px solid #1e293b;
    border-radius: 10px;
    padding: 8px;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 12px;
    color: #cbd5e1;
}
QProgressBar#vuMeter {
    background-color: #0f172a;
    border: none;
    border-radius: 3px;
    height: 6px;
}
QProgressBar#vuMeter::chunk {
    background-color: #38bdf8;
    border-radius: 3px;
}
QTabWidget::pane {
    border: 1px solid #1e293b;
    border-radius: 10px;
    background-color: #0f172a;
}
QTabBar::tab {
    background-color: #131c31;
    color: #94a3b8;
    padding: 8px 14px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    margin-right: 4px;
}
QTabBar::tab:selected {
    background-color: #1e293b;
    color: #f8fafc;
    font-weight: 600;
}
"""


def _make_app_icon() -> QIcon:
    """Create a crisp Freefall icon programmatically without external assets."""
    px = QPixmap(64, 64)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, 64, 64)
    grad.setColorAt(0.0, QColor("#38bdf8"))
    grad.setColorAt(1.0, QColor("#6366f1"))
    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(4, 4, 56, 56, 16, 16)

    painter.setPen(QColor("#ffffff"))
    font = painter.font()
    font.setFamily("Segoe UI")
    font.setPixelSize(34)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(px.rect(), Qt.AlignmentFlag.AlignCenter, "F")
    painter.end()
    return QIcon(px)


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    """Catches Win32 WM_HOTKEY events for Ctrl+Alt+Space."""

    def __init__(self, on_hotkey: Any) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, eventType: bytes, message: Any) -> tuple[bool, int]:
        if sys.platform == "win32" and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self._on_hotkey()
                    return True, 0
            except Exception:
                pass
        return False, 0


class FreefallWindow(QMainWindow):
    """Main Freefall Windows Desktop Companion window."""

    def __init__(self) -> None:
        super().__init__()
        self._settings: WinGuiSettings = load_settings()
        self._engine = FreefallEngine(self)
        self._live_engine = LiveVoiceEngine(self)
        self._recorder = VoiceRecorder(self)
        self._quitting = False

        self._icon = _make_app_icon()
        self.setWindowTitle(f"Freefall Windows — v{__version__}")
        self.setWindowIcon(self._icon)
        self.setMinimumSize(720, 460)
        self.resize(780, 520)

        self._build_ui()
        self._apply_window_flags()
        self._setup_tray()
        self._connect_signals()
        self._sync_ui_from_settings()
        self._register_global_hotkey()

        self._append_log(
            "",
            "info",
            "Freefall Windows hazır. OpenAI, Claude veya Gemini anahtarını Ayarlar'dan ekleyebilir "
            "ya da hemen 'Demo (Offline)' ile test edebilirsin.",
        )

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # ---- Top Bar ----
        top_frame = QFrame()
        top_frame.setObjectName("topBar")
        top = QHBoxLayout(top_frame)
        top.setContentsMargins(14, 10, 14, 10)
        top.setSpacing(10)

        brand = QLabel("Freefall")
        brand.setObjectName("brandTitle")
        ver = QLabel(f"v{__version__} Win")
        ver.setObjectName("versionBadge")
        top.addWidget(brand)
        top.addWidget(ver)

        self._status_pill = QLabel("● Hazır")
        self._status_pill.setObjectName("statusPill")
        top.addWidget(self._status_pill)
        top.addStretch()

        self._provider_combo = QComboBox()
        for vendor in ("gemini", "openai", "anthropic", "demo"):
            self._provider_combo.addItem(PROVIDER_LABELS[vendor], vendor)
        self._provider_combo.setMinimumWidth(160)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        top.addWidget(self._provider_combo)

        self._mode_btn = QPushButton("Dry-Run")
        self._mode_btn.setToolTip("Dry-Run: Fare/klavyeye dokunmadan sadece planı gösterir. LIVE: Gerçek kontrol.")
        self._mode_btn.clicked.connect(self._toggle_mode)
        top.addWidget(self._mode_btn)

        settings_btn = QPushButton("⚙ Ayarlar")
        settings_btn.clicked.connect(self._open_settings)
        top.addWidget(settings_btn)

        root.addWidget(top_frame)

        # ---- Command & Voice Card ----
        cmd_frame = QFrame()
        cmd_frame.setObjectName("commandCard")
        cmd_v = QVBoxLayout(cmd_frame)
        cmd_v.setContentsMargins(14, 12, 14, 12)
        cmd_v.setSpacing(8)

        cmd_row = QHBoxLayout()
        cmd_row.setSpacing(8)

        self._cmd_input = QLineEdit()
        self._cmd_input.setObjectName("commandInput")
        self._cmd_input.setPlaceholderText("İstersen komut yaz veya doğrudan '🔴 Canlı Ses' ile konuş...")
        self._cmd_input.returnPressed.connect(self._start_task)
        cmd_row.addWidget(self._cmd_input, 1)

        self._live_btn = QPushButton("🔴 Canlı Ses")
        self._live_btn.setObjectName("micBtn")
        self._live_btn.setCheckable(True)
        self._live_btn.setToolTip("Gerçek Zamanlı Canlı Mod: Sürekli dinler, ekranı izler, konuşurken işlem yapar (Gemini Live)")
        self._live_btn.toggled.connect(self._on_live_toggled)
        cmd_row.addWidget(self._live_btn)

        self._run_btn = QPushButton("▶ Çalıştır")
        self._run_btn.setObjectName("primaryBtn")
        self._run_btn.clicked.connect(self._start_task)
        cmd_row.addWidget(self._run_btn)

        self._stop_btn = QPushButton("⏹ Durdur")
        self._stop_btn.setObjectName("dangerBtn")
        self._stop_btn.setVisible(False)
        self._stop_btn.clicked.connect(lambda: self._engine.stop_task("GUI Durdur butonu"))
        cmd_row.addWidget(self._stop_btn)

        cmd_v.addLayout(cmd_row)

        # Audio VU Meter
        self._vu_bar = QProgressBar()
        self._vu_bar.setObjectName("vuMeter")
        self._vu_bar.setRange(0, 100)
        self._vu_bar.setValue(0)
        self._vu_bar.setTextVisible(False)
        self._vu_bar.setFixedHeight(5)
        cmd_v.addWidget(self._vu_bar)

        # Quick Chips + Active model hint
        chips_row = QHBoxLayout()
        chips_row.setSpacing(6)
        for label, prompt in [
            ("Ekranda ne var?", "Ekranda ne olduğunu kısaca söyle ve bitir."),
            ("Not Defteri aç", "Windows'ta Not Defteri'ni aç ve içine Merhaba Freefall yaz."),
            ("Demo Test", "Ekrana bak ve örnek dry-run adımlarını çalıştır."),
        ]:
            chip = QPushButton(label)
            chip.setObjectName("chipBtn")
            chip.clicked.connect(lambda _=False, p=prompt: self._use_chip(p))
            chips_row.addWidget(chip)
        chips_row.addStretch()

        self._model_hint = QLabel("")
        self._model_hint.setObjectName("mutedLabel")
        chips_row.addWidget(self._model_hint)
        cmd_v.addLayout(chips_row)

        root.addWidget(cmd_frame)

        # ---- Log Area ----
        log_header = QHBoxLayout()
        log_title = QLabel("Canlı Aktivite & Planlama Günlüğü")
        log_title.setObjectName("mutedLabel")
        log_header.addWidget(log_title)
        log_header.addStretch()

        hotkey_lbl = QLabel("Kısayol: Ctrl+Alt+F  |  Acil Durdurma: Esc x2")
        hotkey_lbl.setObjectName("mutedLabel")
        log_header.addWidget(hotkey_lbl)

        clear_btn = QPushButton("Temizle")
        clear_btn.setObjectName("chipBtn")
        clear_btn.clicked.connect(lambda: self._log_view.clear())
        log_header.addWidget(clear_btn)
        root.addLayout(log_header)

        self._log_view = QTextEdit()
        self._log_view.setObjectName("logView")
        self._log_view.setReadOnly(True)
        root.addWidget(self._log_view, 1)

    def _apply_window_flags(self) -> None:
        was_visible = self.isVisible()
        flags = self.windowFlags()
        if self._settings.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def _setup_tray(self) -> None:
        self._tray = QSystemTrayIcon(self._icon, self)
        self._tray.setToolTip(f"Freefall Windows v{__version__}")

        menu = QMenu()
        act_show = QAction("Göster / Gizle", self)
        act_show.triggered.connect(self._toggle_visibility)
        menu.addAction(act_show)

        act_settings = QAction("Ayarlar (API Anahtarları)", self)
        act_settings.triggered.connect(self._open_settings)
        menu.addAction(act_settings)

        act_stop = QAction("Acil Durdur (Kill Switch)", self)
        act_stop.triggered.connect(lambda: self._engine.stop_task("Tray Acil Durdur"))
        menu.addAction(act_stop)

        menu.addSeparator()
        act_quit = QAction("Çıkış", self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _connect_signals(self) -> None:
        self._engine.status_changed.connect(self._on_status_changed)
        self._engine.log_line.connect(self._append_log)
        self._engine.task_finished.connect(self._on_task_finished)
        self._engine.confirm_requested.connect(self._on_confirm_requested)
        self._engine.transcript_ready.connect(self._on_transcript_ready)
        self._engine.transcript_failed.connect(self._on_transcript_failed)

        self._recorder.level_changed.connect(lambda lvl: self._vu_bar.setValue(int(lvl * 100)))
        self._recorder.error_occurred.connect(self._on_mic_error)

        self._live_engine.status_changed.connect(self._on_status_changed)
        self._live_engine.log_line.connect(self._append_log)
        self._live_engine.level_changed.connect(lambda lvl: self._vu_bar.setValue(int(lvl * 100)))
        self._live_engine.confirm_requested.connect(self._on_confirm_requested)
        self._live_engine.stopped.connect(self._on_live_stopped)

    def _register_global_hotkey(self) -> None:
        if sys.platform != "win32":
            return
        try:
            ok = ctypes.windll.user32.RegisterHotKey(0, HOTKEY_ID, MOD_CONTROL | MOD_ALT, VK_F)
            if ok:
                self._hotkey_filter = _WinHotkeyFilter(self._toggle_visibility)
                QApplication.instance().installNativeEventFilter(self._hotkey_filter)
        except Exception:
            pass

    def _unregister_global_hotkey(self) -> None:
        if sys.platform != "win32":
            return
        try:
            ctypes.windll.user32.UnregisterHotKey(0, HOTKEY_ID)
        except Exception:
            pass

    def _sync_ui_from_settings(self) -> None:
        self._provider_combo.blockSignals(True)
        idx = self._provider_combo.findData(self._settings.active_vendor)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        self._provider_combo.blockSignals(False)

        if self._settings.live_mode:
            self._mode_btn.setText("● LIVE Kontrol")
            self._mode_btn.setObjectName("modeLiveBtn")
        else:
            self._mode_btn.setText("Dry-Run (Güvenli)")
            self._mode_btn.setObjectName("modeDryBtn")
        self._mode_btn.style().unpolish(self._mode_btn)
        self._mode_btn.style().polish(self._mode_btn)

        spec = self._settings.active_provider_spec()
        vendor = self._settings.active_vendor
        key_ok = vendor == "demo" or bool(self._settings.effective_key(vendor))
        key_badge = "✓ Anahtar hazır" if key_ok else "⚠ Anahtar eksik (Ayarlar)"
        self._model_hint.setText(f"{spec}  •  {key_badge}")

    def _on_provider_changed(self) -> None:
        vendor = str(self._provider_combo.currentData())
        self._settings.active_vendor = vendor
        save_settings(self._settings)
        self._sync_ui_from_settings()

    def _toggle_mode(self) -> None:
        if not self._settings.live_mode:
            ans = QMessageBox.question(
                self,
                "LIVE Kontrol Moduna Geçilsin mi?",
                "LIVE modda Freefall farenizi ve klavyenizi gerçek olarak kontrol eder.\n\n"
                "Riskli işlemler için onay penceresi açık kalacaktır ve 1 saniye içinde 2 kez Esc'ye "
                "basarak her şeyi anında durdurabilirsiniz.\n\nDevam edilsin mi?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
        self._settings.live_mode = not self._settings.live_mode
        save_settings(self._settings)
        self._sync_ui_from_settings()

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._settings, self._engine, self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self._settings = dlg.result_settings()
            save_settings(self._settings)
            self._apply_window_flags()
            self._sync_ui_from_settings()
            self._append_log("", "success", f"Ayarlar kaydedildi. Aktif model: {self._settings.active_provider_spec()}")

    def _use_chip(self, prompt: str) -> None:
        self._cmd_input.setText(prompt)
        self._cmd_input.setFocus()

    def _start_task(self) -> None:
        text = self._cmd_input.text().strip()
        if not text:
            return
        if self._engine.is_running:
            return

        vendor = self._settings.active_vendor
        if vendor != "demo" and not self._settings.effective_key(vendor):
            self._append_log(
                "",
                "warn",
                f"{PROVIDER_LABELS[vendor]} için API anahtarı bulunamadı. Ayarlar penceresi açılıyor...",
            )
            self._open_settings()
            if not self._settings.effective_key(self._settings.active_vendor) and self._settings.active_vendor != "demo":
                return

        self._cmd_input.clear()
        self._run_btn.setVisible(False)
        self._stop_btn.setVisible(True)
        self._cmd_input.setEnabled(False)
        self._live_btn.setEnabled(False)
        self._engine.run_task(text, self._settings)

    def _on_live_toggled(self, checked: bool) -> None:
        if checked:
            if not self._settings.effective_key("gemini"):
                self._live_btn.blockSignals(True)
                self._live_btn.setChecked(False)
                self._live_btn.blockSignals(False)
                self._append_log("", "warn", "Canlı Ses modu için Google Gemini API anahtarı gerekli.")
                return
            self._live_btn.setText("⏹ Canlıyı Durdur")
            self._run_btn.setEnabled(False)
            self._cmd_input.setEnabled(False)
            self._live_engine.start(self._settings)
        else:
            self._live_engine.stop("Kullanıcı Canlı Modu kapattı")

    def _on_live_stopped(self) -> None:
        self._live_btn.blockSignals(True)
        self._live_btn.setChecked(False)
        self._live_btn.setText("🔴 Canlı Ses")
        self._live_btn.blockSignals(False)
        self._run_btn.setEnabled(True)
        self._cmd_input.setEnabled(True)

    def _on_mic_toggled(self, checked: bool) -> None:
        if checked:
            if self._settings.effective_stt_spec() == "off":
                self._mic_btn.blockSignals(True)
                self._mic_btn.setChecked(False)
                self._mic_btn.blockSignals(False)
                self._append_log(
                    "",
                    "warn",
                    "Ses tanıma için Ayarlar'dan Google Gemini veya OpenAI API anahtarı girmeniz gerekir.",
                )
                return
            if self._recorder.start():
                self._mic_btn.setText("⏹ Dinliyor...")
                self._on_status_changed("listening", "Dinliyor...")
            else:
                self._mic_btn.blockSignals(True)
                self._mic_btn.setChecked(False)
                self._mic_btn.blockSignals(False)
        else:
            pcm = self._recorder.stop()
            self._mic_btn.setText("🎙 Konuş")
            if len(pcm) < 3200:
                self._on_status_changed("idle", "Hazır")
                self._append_log("", "muted", "Kayıt çok kısa, iptal edildi.")
                return
            self._on_status_changed("starting", "Ses çözümleniyor...")
            self._engine.transcribe_audio(pcm, VoiceRecorder.SAMPLE_RATE, self._settings)

    def _on_mic_error(self, msg: str) -> None:
        self._mic_btn.blockSignals(True)
        self._mic_btn.setChecked(False)
        self._mic_btn.setText("🎙 Konuş")
        self._mic_btn.blockSignals(False)
        self._append_log("", "error", msg)

    def _on_transcript_ready(self, text: str) -> None:
        self._append_log("", "success", f'Ses algılandı: "{text}"')
        self._cmd_input.setText(text)
        self._on_status_changed("idle", "Hazır")
        if self._settings.auto_run_voice:
            QTimer.singleShot(150, self._start_task)

    def _on_transcript_failed(self, msg: str) -> None:
        self._append_log("", "error", msg)
        self._on_status_changed("error", "Ses Hatası")

    def _on_status_changed(self, state: str, label: str) -> None:
        colors = {
            "idle": "#34d399",
            "starting": "#38bdf8",
            "listening": "#fb7185",
            "running": "#60a5fa",
            "confirm": "#fbbf24",
            "stopping": "#f87171",
            "error": "#f87171",
        }
        dot = colors.get(state, "#94a3b8")
        self._status_pill.setText(f"<span style='color:{dot};'>●</span> {html.escape(label)}")

    def _on_task_finished(self, status: str, summary: str, turns: int, commands: int) -> None:
        self._run_btn.setVisible(True)
        self._stop_btn.setVisible(False)
        self._cmd_input.setEnabled(True)
        self._live_btn.setEnabled(True)
        self._cmd_input.setFocus()

    def _on_confirm_requested(self, cmd_desc: str, reason: str, risk_text: str, box: dict[str, Any]) -> None:
        dlg = ConfirmActionDialog(cmd_desc, reason, risk_text, self)
        dlg.raise_()
        dlg.activateWindow()
        box["approved"] = dlg.exec() == QDialog.DialogCode.Accepted
        box["event"].set()

    def _append_log(self, ts: str, level: str, msg: str) -> None:
        palette = {
            "info": "#cbd5e1",
            "action": "#38bdf8",
            "success": "#34d399",
            "warn": "#fbbf24",
            "error": "#f87171",
            "muted": "#64748b",
        }
        color = palette.get(level, "#cbd5e1")
        prefix = f"<span style='color:#64748b;'>[{html.escape(ts)}]</span> " if ts else ""
        safe = html.escape(msg)
        self._log_view.append(f"{prefix}<span style='color:{color};'>{safe}</span>")

    def _toggle_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self.showNormal()
            self.raise_()
            self.activateWindow()
            self._cmd_input.setFocus()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._toggle_visibility()

    def closeEvent(self, event: Any) -> None:
        if not self._quitting and self._settings.minimize_to_tray:
            event.ignore()
            self.hide()
            self._tray.showMessage(
                "Freefall arka planda çalışıyor",
                "Geri açmak için Ctrl+Alt+F'e basın veya sistem tepsisindeki ikona tıklayın.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )
            return
        self._unregister_global_hotkey()
        self._engine.stop_task("Uygulama kapatıldı")
        self._live_engine.stop("Uygulama kapatıldı")
        self._tray.hide()
        event.accept()

    def _quit_app(self) -> None:
        self._quitting = True
        self.close()
        QApplication.quit()


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Freefall")
    app.setStyleSheet(DARK_QSS)
    win = FreefallWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
