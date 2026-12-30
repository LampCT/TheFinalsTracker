# Migration Plan: FinalsTracker → RapidOCR

A phased plan to replace `ocr.ps1` (Windows OCR + PowerShell) with in-memory `RapidOCR` + `mss`. See [RAPIDOCR_HANDOFF.md](RAPIDOCR_HANDOFF.md) for benchmark data, config, and the `{t, x, y}` word-splitting adapter.

---

## Phase 1 — Build In-Memory OCR Backend (`ocr_engine.py`)
1. Create a Python module (`ocr_engine.py`) wrapping `RapidOCR` (`PP-OCRv4 Mobile EN`, `Global.use_cls=False`) and `mss`.
2. Implement the screen/region interface `watch.py` already uses:
   - `grab(key, region)` → capture BGR NumPy array in RAM (no BMP/PNG encoding).
   - `read_frame(key, scale, name)` / `region(name, region, scale)` → run `RapidOCR` and return `[{"t", "x", "y"}, ...]` normalized to the full screen.
   - `probe(...)` / `pixel(...)` → read BGR pixel values directly from `mss` in RAM (replaces `ocr.ps1`'s `c x y ...` command).
   - `keep(key)` / `drop(key)` → save PNG only on `--lean` failures, otherwise discard from RAM.

## Phase 2 — Validate Parsers Against Curated `screens/`
1. Run `ocr_engine.py` offline over all 14 images in `rapidocr_handoff/screens/` using `watch.py`'s exact regions (`STRIP`, `MENUCORNER`, `HUDTIME`, `MYCARD`, `MYROW`, `TABREG`, `RANKBOX`, `LOADREG`).
2. Feed the outputs into `watch.py`'s parsers (`parse_strip`, `parse_perf`, `parse_score`, `parse_rank`, `parse_team`, `parse_menu`, `parse_loading`, `parse_hud`, `parse_prog`) and verify every screen parses cleanly.
3. Tune `Det.limit_side_len` (e.g., `1920` for wide/short `STRIP` regions) and `scale` per region if any small text is missed.

## Phase 3 — Swap `watch.py` & Add Tests
1. Replace the `ocr.ps1` subprocess pipe in `watch.py` with `ocr_engine.py`.
2. Keep `test_tracker.py` passing (`FakeScreen` + `fixtures/*.json`) and add a regression test that exercises `ocr_engine.py` + `watch.py` parsers on `rapidocr_handoff/screens/`.
3. Optional: test `onnxruntime-directml` on Windows for GPU-accelerated inference.

## Phase 4 — Packaging & Cleanup
1. Update `build.py`, `install.py`, and `README.md` to account for external dependencies (`rapidocr`, `onnxruntime` / `onnxruntime-directml`, `mss`, `opencv-python-headless`) and model caching (a pure-stdlib `.pyz` alone won't bundle native ONNX/OpenCV wheels).
2. Smoke-test on a live match (Menu → Queue → Loading → HUD → Summary → Scoreboard → Progression).
3. Retire `ocr.ps1` once live runs are verified.
