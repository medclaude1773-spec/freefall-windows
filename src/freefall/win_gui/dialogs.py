"""Settings and Safety Confirmation dialogs for Freefall Windows GUI."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .engine import FreefallEngine
from .settings_store import (
    KEY_ENV_MAP,
    LANGUAGE_OPTIONS,
    PROVIDER_LABELS,
    PROVIDER_MODELS,
    STT_OPTIONS,
    WinGuiSettings,
)


class ConfirmActionDialog(QDialog):
    """Always-on-top Safety Gate modal asking the user to approve or deny a risky action."""

    def __init__(self, cmd_desc: str, reason: str, risk_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Freefall Güvenlik Onayı")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(440)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        header = QLabel("⚠️  Riskli İşlem Onayı Gerekiyor")
        header.setObjectName("confirmHeader")
        layout.addWidget(header)

        card = QFrame()
        card.setObjectName("confirmCard")
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(6)

        cmd_lbl = QLabel(f"<b>Komut:</b> {cmd_desc}")
        cmd_lbl.setWordWrap(True)
        reason_lbl = QLabel(f"<b>Neden soruluyor:</b> {reason}")
        reason_lbl.setWordWrap(True)
        risk_lbl = QLabel(f"<b>Risk skoru:</b> {risk_text}")

        card_layout.addWidget(cmd_lbl)
        card_layout.addWidget(reason_lbl)
        card_layout.addWidget(risk_lbl)
        layout.addWidget(card)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        deny_btn = QPushButton("Reddet (Deny)")
        deny_btn.setObjectName("dangerBtn")
        deny_btn.clicked.connect(self.reject)

        allow_btn = QPushButton("İzin Ver (Allow)")
        allow_btn.setObjectName("primaryBtn")
        allow_btn.clicked.connect(self.accept)

        btn_row.addWidget(deny_btn)
        btn_row.addWidget(allow_btn)
        layout.addLayout(btn_row)


class SettingsDialog(QDialog):
    """Tabbed settings dialog for OpenAI, Claude, Gemini keys, models, voice, and safety."""

    def __init__(
        self,
        settings: WinGuiSettings,
        engine: FreefallEngine,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Freefall Ayarları")
        self.setMinimumSize(580, 480)
        self._settings = settings
        self._engine = engine

        self._key_inputs: dict[str, QLineEdit] = {}
        self._key_status: dict[str, QLabel] = {}
        self._model_combos: dict[str, QComboBox] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        tabs = QTabWidget()
        tabs.addTab(self._build_keys_tab(), "API Anahtarları (OpenAI / Claude / Gemini)")
        tabs.addTab(self._build_model_voice_tab(), "Model & Ses")
        tabs.addTab(self._build_safety_tab(), "Güvenlik & Ekran")
        root.addWidget(tabs)

        btn_row = QHBoxLayout()
        hint = QLabel("Anahtarlar ~/.config/freefall/win_gui.json içine kaydedilir.")
        hint.setObjectName("mutedLabel")
        btn_row.addWidget(hint)
        btn_row.addStretch()

        cancel_btn = QPushButton("İptal")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Kaydet")
        save_btn.setObjectName("primaryBtn")
        save_btn.clicked.connect(self.accept)

        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        root.addLayout(btn_row)

        self._engine.provider_tested.connect(self._on_provider_tested)

    def _build_keys_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        layout.setContentsMargins(12, 14, 12, 12)

        intro = QLabel(
            "OpenAI, Claude (Anthropic) ve Google Gemini API anahtarlarını buraya girebilirsin. "
            "Boş bırakırsan Windows ortam değişkenleri (OPENAI_API_KEY, ANTHROPIC_API_KEY, GEMINI_API_KEY) otomatik kullanılır."
        )
        intro.setWordWrap(True)
        intro.setObjectName("mutedLabel")
        layout.addWidget(intro)

        for vendor in ("openai", "anthropic", "gemini"):
            box = QFrame()
            box.setObjectName("settingsCard")
            vbox = QVBoxLayout(box)
            vbox.setSpacing(6)

            top = QHBoxLayout()
            title = QLabel(f"<b>{PROVIDER_LABELS[vendor]}</b>  ({KEY_ENV_MAP[vendor]})")
            top.addWidget(title)
            top.addStretch()

            src = self._settings.key_source(vendor)
            badge_text = (
                "Kayıtlı" if src == "saved" else ("Ortam Değişkeni" if src == "env" else "Anahtar Yok")
            )
            status_lbl = QLabel(badge_text)
            status_lbl.setObjectName("statusOk" if src != "missing" else "statusWarn")
            self._key_status[vendor] = status_lbl
            top.addWidget(status_lbl)
            vbox.addLayout(top)

            row = QHBoxLayout()
            edit = QLineEdit()
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.setPlaceholderText(f"{KEY_ENV_MAP[vendor]} yapıştırın...")
            edit.setText(self._settings.api_keys.get(vendor, ""))
            self._key_inputs[vendor] = edit
            row.addWidget(edit, 1)

            eye_btn = QPushButton("Göster")
            eye_btn.setCheckable(True)
            eye_btn.toggled.connect(
                lambda checked, e=edit, b=eye_btn: (
                    e.setEchoMode(QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password),
                    b.setText("Gizle" if checked else "Göster"),
                )
            )
            row.addWidget(eye_btn)

            test_btn = QPushButton("Test Et")
            test_btn.clicked.connect(lambda _=False, v=vendor: self._test_vendor(v))
            row.addWidget(test_btn)
            vbox.addLayout(row)

            # Model selector per provider
            mrow = QHBoxLayout()
            mrow.addWidget(QLabel("Varsayılan Model:"))
            combo = QComboBox()
            combo.setEditable(True)
            for m in PROVIDER_MODELS[vendor]:
                combo.addItem(m)
            current_model = self._settings.models.get(vendor, PROVIDER_MODELS[vendor][0])
            idx = combo.findText(current_model)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            else:
                combo.setEditText(current_model)
            self._model_combos[vendor] = combo
            mrow.addWidget(combo, 1)
            vbox.addLayout(mrow)

            layout.addWidget(box)

        layout.addStretch()
        return page

    def _build_model_voice_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setSpacing(12)
        form.setContentsMargins(14, 16, 14, 14)

        self._active_vendor_combo = QComboBox()
        for key in ("gemini", "openai", "anthropic", "demo"):
            self._active_vendor_combo.addItem(PROVIDER_LABELS[key], key)
        idx = self._active_vendor_combo.findData(self._settings.active_vendor)
        if idx >= 0:
            self._active_vendor_combo.setCurrentIndex(idx)
        form.addRow("Aktif Sağlayıcı:", self._active_vendor_combo)

        self._stt_combo = QComboBox()
        for spec, label in STT_OPTIONS:
            self._stt_combo.addItem(label, spec)
        sidx = self._stt_combo.findData(self._settings.stt_spec)
        if sidx >= 0:
            self._stt_combo.setCurrentIndex(sidx)
        form.addRow("Ses Tanıma (STT):", self._stt_combo)

        self._lang_combo = QComboBox()
        for code, label in LANGUAGE_OPTIONS:
            self._lang_combo.addItem(label, code)
        lidx = self._lang_combo.findData(self._settings.stt_language)
        if lidx >= 0:
            self._lang_combo.setCurrentIndex(lidx)
        form.addRow("Dil:", self._lang_combo)

        self._auto_run_voice = QCheckBox("Sesle konuşmayı bitirince komutu otomatik çalıştır")
        self._auto_run_voice.setChecked(self._settings.auto_run_voice)
        form.addRow("", self._auto_run_voice)

        self._max_turns = QSpinBox()
        self._max_turns.setRange(1, 60)
        self._max_turns.setValue(self._settings.max_turns)
        form.addRow("Maksimum Tur Sayısı:", self._max_turns)

        self._fps_spin = QDoubleSpinBox()
        self._fps_spin.setRange(0.5, 10.0)
        self._fps_spin.setSingleStep(0.5)
        self._fps_spin.setValue(self._settings.fps)
        form.addRow("Ekran Yakalama FPS:", self._fps_spin)

        return page

    def _build_safety_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setSpacing(12)
        form.setContentsMargins(14, 16, 14, 14)

        self._confirm_chk = QCheckBox("Riskli işlemlerde (silme, gönderme, kapatma) onay penceresi göster")
        self._confirm_chk.setChecked(self._settings.confirmations)
        form.addRow("Güvenlik Onayı:", self._confirm_chk)

        self._top_chk = QCheckBox("Freefall penceresini her zaman üstte tut (Floating HUD)")
        self._top_chk.setChecked(self._settings.always_on_top)
        form.addRow("Pencere:", self._top_chk)

        self._tray_chk = QCheckBox("Pencere kapatılınca sistem tepsisine (Tray) küçült")
        self._tray_chk.setChecked(self._settings.minimize_to_tray)
        form.addRow("Sistem Tepsisi:", self._tray_chk)

        self._display_combo = QComboBox()
        self._display_combo.addItem("Ana Ekran (Otomatik)", 0)
        try:
            from ..capture.displays import list_displays

            for d in list_displays():
                self._display_combo.addItem(
                    f"Ekran #{d.display_id} ({d.width_pt:.0f}x{d.height_pt:.0f} px)",
                    d.display_id,
                )
        except Exception:
            pass
        didx = self._display_combo.findData(self._settings.display_index)
        if didx >= 0:
            self._display_combo.setCurrentIndex(didx)
        form.addRow("Yakalanacak Ekran:", self._display_combo)

        info = QLabel(
            "<b>Kısayollar:</b><br>"
            "• <b>Ctrl + Alt + F</b>: Freefall penceresini öne getir / gizle<br>"
            "• <b>Esc x2 (1 saniye içinde)</b>: Acil Durdurma (Kill Switch) — tüm fare/klavye hareketlerini anında keser"
        )
        info.setWordWrap(True)
        info.setObjectName("mutedLabel")
        form.addRow("", info)

        return page

    def _test_vendor(self, vendor: str) -> None:
        lbl = self._key_status[vendor]
        lbl.setText("Test ediliyor...")
        lbl.setObjectName("statusWarn")
        lbl.style().unpolish(lbl)
        lbl.style().polish(lbl)
        temp = self.result_settings()
        self._engine.test_provider(vendor, temp)

    def _on_provider_tested(self, vendor: str, ok: bool, detail: str) -> None:
        if vendor not in self._key_status:
            return
        lbl = self._key_status[vendor]
        short = detail if len(detail) <= 44 else detail[:41] + "..."
        lbl.setText(f"✓ {short}" if ok else f"✗ {short}")
        lbl.setToolTip(detail)
        lbl.setObjectName("statusOk" if ok else "statusErr")
        lbl.style().unpolish(lbl)
        lbl.style().polish(lbl)

    def result_settings(self) -> WinGuiSettings:
        models = dict(self._settings.models)
        for vendor, combo in self._model_combos.items():
            models[vendor] = combo.currentText().strip()

        api_keys = dict(self._settings.api_keys)
        for vendor, edit in self._key_inputs.items():
            api_keys[vendor] = edit.text().strip()

        return WinGuiSettings(
            active_vendor=str(self._active_vendor_combo.currentData()),
            models=models,
            api_keys=api_keys,
            live_mode=self._settings.live_mode,
            confirmations=self._confirm_chk.isChecked(),
            stt_spec=str(self._stt_combo.currentData()),
            stt_language=str(self._lang_combo.currentData()),
            auto_run_voice=self._auto_run_voice.isChecked(),
            display_index=int(self._display_combo.currentData() or 0),
            fps=float(self._fps_spin.value()),
            max_turns=int(self._max_turns.value()),
            always_on_top=self._top_chk.isChecked(),
            minimize_to_tray=self._tray_chk.isChecked(),
            show_log=self._settings.show_log,
        )
