# Construction Asset Processor — 2D Image Asset Filter & Preparation

**Construction Asset Processor** is an image asset filter and preparation workstation built with Python and PySide6 (Qt) for 2D side-view construction games (Flutter + Flame).

It takes raw, AI-generated images and turns them into clean, game-ready assets with minimal manual work, operating in **TWO MODES** that share the **SAME CORE ENGINES** (zero duplicated logic).

---

## 🎯 Core Architecture: Two Modes, One Engine

```
                             ┌─────────────────────────────────┐
                             │    Unified Processor Registry   │
                             │       (core/processors/)        │
                             └──────────────┬──────────────────┘
                                            │
                    ┌───────────────────────┴───────────────────────┐
                    ▼                                               ▼
         ┌─────────────────────┐                         ┌─────────────────────┐
         │       MODE A:       │                         │       MODE B:       │
         │    Auto Pipeline    │                         │   Separate Tools    │
         │("Process Everything"│                         │ (Run features alone │
         │   in 9 fixed steps) │                         │  on selected items) │
         └──────────┬──────────┘                         └──────────┬──────────┘
                    │                                               │
                    └───────────────────────┬───────────────────────┘
                                            ▼
                                ┌───────────────────────┐
                                │   Review Queue & QA   │
                                └───────────┬───────────┘
                                            ▼
                                ┌───────────────────────┐
                                │   Game Ready Export   │
                                │output/game_ready/<cat>│
                                └───────────────────────┘
```

- **MODE A — AUTO PIPELINE ("Process Everything")**: One-click background worker running all 9 processing steps sequentially with live progress, pause/resume/cancel, and SQLite checkpoints.
- **MODE B — SEPARATE TOOLS**: Run each processor standalone on selected images with interactive sliders, parameter tuning, and live before/after comparison.

---

## 🛡️ Global Non-Destructive Rules

1. **Originals are Never Modified**: Raw source files in `catalog/` are strictly read-only. Original files are never modified, moved, renamed, or deleted. Verified by SHA-256 before and after every run.
2. **Operations on Copies**: All edits, inpainting, background cutouts, and edge trims happen on copies in `output/pipeline/<step>/` with safe collision handling (`_01`, `_02`).
3. **Reversible & Reviewable**: Before-versions are preserved in SQLite with live checkerboard before/after inspection.
4. **Crash-Resilience**: Checkpoints saved after every step. If killed mid-run, reopening resumes smoothly where it left off.
5. **Zero Fabrication & Fallback**: If an optional dependency (`EasyOCR`, `rembg`) is missing, the app explicitly falls back to high-speed local OpenCV computer-vision engines.

---

## ⚙️ The 9-Step Auto Pipeline Sequence

When running **Mode A ("Process Everything")**, assets flow through 9 fixed, sensible steps:

1. **Integrity & Dedupe (`dedupe`)**: Skips corrupted files; groups exact (SHA-256) and perceptual near-duplicates (dHash); retains the cleanest master.
2. **AI Classification (`classification`)**: Identifies category (vehicle, tool, environment, UI) and composition type (single object, multi-object grid, sprite sheet, background scene).
3. **Text Cleanup (`text_cleanup`)**: Detects unwanted labels/captions/numbers and inpaints them on a copy using OpenCV. Protects intentional UI text; flags excessive text (>20% area) for AI regeneration.
4. **Watermark Cleanup (`watermark_cleanup`)**: Detects attribution stamps, corner marks, and translucent badges and removes them with inpainting on a copy.
5. **Collection Splitter (`splitter`)**: Separates multi-object images into individual cutouts with configurable padding. Protects background scenes and sprite sheets.
6. **Background Removal (`background_removal`)**: Removes solid white/studio backdrops from isolated objects. Automatically skips background scenes, environments, and existing RGBA images.
7. **Edge Cleanup & Trim (`edge_cleanup`)**: Eliminates fringe color halos and trims transparent margins to a clean configurable padding (e.g. 8px).
8. **Quality Validation (`validate`)**: Verifies resolution bounds, blur sharpness score (Laplacian variance), true RGBA transparency, and re-checks results for leftover text or watermark signatures.
9. **Smart Renaming (`renaming`)**: Generates clean, standard snake_case filenames (e.g. `excavator_yellow_bucket_01.png`).

---

## 🏷️ Verdicts & Confidence Scoring

Every asset receives a confidence score (0–100) and an automatic verdict:
- **`GAME READY`** (Green): Passed all quality checks with confidence $\ge 85$. Ready for export without manual touch.
- **`NEEDS REVIEW`** (Amber): Significant edits applied or confidence 60–84. Requires quick operator check.
- **`NEEDS REGENERATE`** (Purple): Unfixable issues (corrupted, text covering $>20\%$ of area, watermark unremovable cleanly, blurry). Generates a tailored AI prompt fix for your generator.
- **`REJECTED`** (Red): Duplicate, confirmed unusable, or off-topic.

---

## 🔍 Review Queue & Keyboard Shortcuts

The Review Queue (`ui/views/gallery_view.py`) provides rapid gallery inspection with live counters and keyboard shortcuts:

| Shortcut | Action | Description |
|---|---|---|
| `A` or `K` | **Approve / Ready** | Marks selected asset as `GAME READY` |
| `R` | **Reject** | Marks selected asset as `REJECTED` |
| `G` | **Regenerate** | Marks selected asset as `NEEDS REGENERATE` |
| `F` | **Review** | Marks selected asset as `NEEDS REVIEW` |
| `Left` / `Up` | **Previous** | Navigates to previous asset |
| `Right` / `Down` | **Next** | Navigates to next asset |
| `C` / Double-Click | **Compare** | Opens side-by-side Before/After comparison dialog |

---

## 📦 Game Ready Export Structure

Approved assets are exported to `output/game_ready/<category>/` via **Step 5: Export**:

```
output/
  game_ready/
    manifest.csv            # MD5 hash, dimensions, category, export date
    regenerate_list.md      # AI prompt fix recommendations for damaged images
    rejected_report.md      # Audit log of rejected files and reasons
    vehicles/               # Clean exported RGBA PNGs
    tools/
    environments/
    ui/
```

- **Collision Safe**: Existing target files automatically append `_01`, `_02`.
- **Readback Verification**: Re-reads every exported file and confirms MD5 matches before declaring success.
- **Zero Game Code Edits**: Never touches external Flutter game projects or `pubspec.yaml`.

---

## 🚀 Launching the App

- **Batch Launcher**: Double-click `Launch_App.bat`
- **Command Line**:
  ```powershell
  .venv\Scripts\python.exe main.py
  ```
