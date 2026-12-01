"""
Pipeline Settings Dialog for Construction Asset Processor (Step 3).
Configures execution profiles, per-step toggles, threshold sliders, and category rules.
Persists settings across sessions via SQLite.
"""

from typing import Any, Dict

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from app.config import THEME_COLORS
from core.database import db
from core.pipeline_engine import PIPELINE_STEP_ORDER, PipelineProfile


class PipelineSettingsDialog(QDialog):
    """Configuration dialog for Auto Pipeline presets and thresholds."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Auto Pipeline Settings & Profiles")
        self.resize(560, 680)
        self.setModal(True)
        self._load_saved_profile()
        self._build_ui()

    def _load_saved_profile(self):
        """Retrieve persisted profile from database or load Balanced default."""
        saved = db.get_setting("pipeline_profile")
        if isinstance(saved, dict) and "name" in saved:
            self.profile = PipelineProfile(
                name=saved.get("name", "Balanced"),
                scene_text_policy=saved.get("scene_text_policy", "needs_review"),
                step_toggles=saved.get("step_toggles", {}),
                step_settings=saved.get("step_settings", {}),
                category_rules=saved.get("category_rules", {}),
            )
        else:
            self.profile = PipelineProfile.get_preset("Balanced")

    def _build_ui(self):
        c = THEME_COLORS
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.setContentsMargins(18, 18, 18, 18)

        # 1. Preset Selector
        preset_box = QGroupBox("Processing Profile Preset")
        p_layout = QHBoxLayout(preset_box)
        p_layout.addWidget(QLabel("Preset:"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(["Balanced", "Safe", "Fast"])
        self.preset_combo.setCurrentText(self.profile.name)
        self.preset_combo.currentTextChanged.connect(self._on_preset_changed)
        p_layout.addWidget(self.preset_combo)

        self.preset_desc = QLabel()
        self.preset_desc.setStyleSheet(f"color: {c['text_muted']}; font-size: 11px;")
        self._update_preset_desc(self.profile.name)
        p_layout.addWidget(self.preset_desc)
        layout.addWidget(preset_box)

        # 2. Step Toggles Group
        step_box = QGroupBox("Pipeline Steps (Execution Order)")
        s_layout = QVBoxLayout(step_box)
        s_layout.setSpacing(6)
        self.step_checks: Dict[str, QCheckBox] = {}

        step_labels = {
            "dedupe": "1. Integrity & Dedupe Check (SHA-256 + Perceptual Hash)",
            "classification": "2. AI Classification (Category & Composition)",
            "text_cleanup": "3. Text Cleanup (Detect & Inpaint on copy)",
            "watermark_cleanup": "4. Watermark Cleanup (Attribution Inpainting)",
            "splitter": "5. Collection Splitter (Separate Multi-Object Cutouts)",
            "background_removal": "6. Background Removal (Isolated Objects Only)",
            "edge_cleanup": "7. Edge Cleanup & Trim (Margin & Halo Suppression)",
            "validate": "8. Quality Validation (Blur, Transparency, Leftover Text)",
            "renaming": "9. Smart Renaming (Snake_case Game Standard)",
        }

        for step in PIPELINE_STEP_ORDER:
            cb = QCheckBox(step_labels.get(step, step))
            cb.setChecked(self.profile.step_toggles.get(step, True))
            self.step_checks[step] = cb
            s_layout.addWidget(cb)
        layout.addWidget(step_box)

        # 3. Sliders & Thresholds
        thresh_box = QGroupBox("Thresholds & Strengths")
        t_form = QFormLayout(thresh_box)
        t_form.setSpacing(8)

        # Padding slider
        self.padding_slider = QSlider(Qt.Horizontal)
        self.padding_slider.setRange(0, 32)
        cur_pad = self.profile.step_settings.get("edge_cleanup", {}).get("padding", 8)
        self.padding_slider.setValue(cur_pad)
        self.padding_val_lbl = QLabel(f"{cur_pad} px")
        self.padding_slider.valueChanged.connect(lambda v: self.padding_val_lbl.setText(f"{v} px"))
        h_pad = QHBoxLayout()
        h_pad.addWidget(self.padding_slider)
        h_pad.addWidget(self.padding_val_lbl)
        t_form.addRow("Transparent Trim Padding:", h_pad)

        # Inpaint Max Area Ratio slider
        self.inpaint_slider = QSlider(Qt.Horizontal)
        self.inpaint_slider.setRange(5, 40)
        cur_ratio = int(self.profile.step_settings.get("text_cleanup", {}).get("max_inpaint_area_ratio", 0.20) * 100)
        self.inpaint_slider.setValue(cur_ratio)
        self.inpaint_val_lbl = QLabel(f"{cur_ratio}%")
        self.inpaint_slider.valueChanged.connect(lambda v: self.inpaint_val_lbl.setText(f"{v}%"))
        h_inp = QHBoxLayout()
        h_inp.addWidget(self.inpaint_slider)
        h_inp.addWidget(self.inpaint_val_lbl)
        t_form.addRow("Max Inpaint Text Area:", h_inp)
        layout.addWidget(thresh_box)

        # 4. Category Rules & Scene Text Policy Toggle
        cat_box = QGroupBox("Category Rules & Scene Text Policy")
        c_layout = QVBoxLayout(cat_box)
        self.rule_env_bg = QCheckBox("Never remove background on environment / scene images")
        self.rule_env_bg.setChecked(True)
        self.rule_env_split = QCheckBox("Never split panoramic background scenes into pieces")
        self.rule_env_split.setChecked(True)
        c_layout.addWidget(self.rule_env_bg)
        c_layout.addWidget(self.rule_env_split)

        policy_row = QHBoxLayout()
        policy_row.addWidget(QLabel("Scene Text Policy:"))
        self.scene_text_toggle = QPushButton()
        self.scene_text_toggle.setCheckable(True)
        self.scene_text_toggle.setCursor(Qt.PointingHandCursor)
        is_log_only = (getattr(self.profile, "scene_text_policy", "needs_review") == "log_only")
        self.scene_text_toggle.setChecked(is_log_only)
        self.scene_text_toggle.clicked.connect(self._update_scene_policy_button)
        self._update_scene_policy_button()
        policy_row.addWidget(self.scene_text_toggle, stretch=1)
        c_layout.addLayout(policy_row)
        layout.addWidget(cat_box)

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        save_btn = QPushButton("Save Settings")
        save_btn.setStyleSheet(f"background-color: {c['accent_primary']}; color: {c['text_inverse']}; font-weight: bold; padding: 6px 18px;")
        save_btn.clicked.connect(self._save_settings)
        btn_layout.addWidget(save_btn)
        layout.addLayout(btn_layout)

    def _update_preset_desc(self, name: str):
        descs = {
            "Safe": "Minimal auto edits; flags questionable assets for review.",
            "Balanced": "Standard auto-cleaning with safe threshold bounds.",
            "Fast": "Aggressive cleaning & auto-approval on high confidence.",
        }
        self.preset_desc.setText(descs.get(name, ""))

    def _on_preset_changed(self, text: str):
        preset = PipelineProfile.get_preset(text)
        self._update_preset_desc(text)
        for step, cb in self.step_checks.items():
            cb.setChecked(preset.step_toggles.get(step, True))
        pad = preset.step_settings.get("edge_cleanup", {}).get("padding", 8)
        self.padding_slider.setValue(pad)
        ratio = int(preset.step_settings.get("text_cleanup", {}).get("max_inpaint_area_ratio", 0.20) * 100)
        self.inpaint_slider.setValue(ratio)

    def _update_scene_policy_button(self):
        if self.scene_text_toggle.isChecked():
            self.scene_text_toggle.setText("Log-Only (allow short signage on scenes)")
            self.scene_text_toggle.setStyleSheet("background-color: #0d9488; color: white; font-weight: bold; padding: 5px 10px; border-radius: 4px;")
        else:
            self.scene_text_toggle.setText("Needs Review (Default: flag all scene text)")
            self.scene_text_toggle.setStyleSheet("background-color: #d97706; color: white; font-weight: bold; padding: 5px 10px; border-radius: 4px;")

    def _save_settings(self):
        """Persist current UI selections into profile and save to SQLite."""
        toggles = {step: cb.isChecked() for step, cb in self.step_checks.items()}
        scene_policy = "log_only" if self.scene_text_toggle.isChecked() else "needs_review"
        settings = {
            "edge_cleanup": {"padding": self.padding_slider.value(), "suppress_halo": True},
            "text_cleanup": {"max_inpaint_area_ratio": self.inpaint_slider.value() / 100.0, "scene_text_policy": scene_policy},
            "watermark_cleanup": {"max_inpaint_area_ratio": self.inpaint_slider.value() / 100.0 * 0.8},
            "background_removal": {"refine_iterations": 3},
        }
        category_rules = {
            "environment": {
                "skip_background_removal": self.rule_env_bg.isChecked(),
                "skip_splitter": self.rule_env_split.isChecked(),
            },
            "background_scene": {
                "skip_background_removal": self.rule_env_bg.isChecked(),
                "skip_splitter": self.rule_env_split.isChecked(),
            },
        }

        profile_dict = {
            "name": self.preset_combo.currentText(),
            "scene_text_policy": scene_policy,
            "step_toggles": toggles,
            "step_settings": settings,
            "category_rules": category_rules,
        }
        db.set_setting("pipeline_profile", profile_dict)
        self.accept()
