# RapidOCR Porting Handoff — FinalsTracker

This folder contains:
- `screens/` — 14 curated full-resolution (`1920×1080` / `1919×1079`) PNGs covering the UI states `watch.py` reads.
- `benchmark/` — the benchmark scripts (`benchmark_ocr.py`, `benchmark_fast.py`, `benchmark_roi.py`) used to evaluate Windows OCR vs. RapidOCR on THE FINALS UI.

---

## 1. Benchmark Summary (6 Screens, 75 Ground-Truth Tokens, 1024×576 CPU)

| Engine / Config | Accuracy | Matched | Avg Latency | Notes |
|---|---:|---:|---:|---|
| **WinOCR (1×)** | 24.0% | 18/75 | 109 ms | Misses slanted headers, `#` tags, and `RS` numbers |
| **WinOCR (2×)** | 37.3% | 28/75 | 251 ms | Still misses most scoreboard names & `RS` scores |
| **RapidOCR v4 Mobile (EN, `use_cls=False`, 1×)** | **92.0%** | **69/75** | **2,029 ms** | **Best overall balance** (`19–20/21` on Scoreboard) |
| **RapidOCR v5 Mobile (EN, 2×)** | 92.0% | 69/75 | 2,589 ms | `17/17` on Tournament Result, weaker on `#` tags (`15/21`) |
| **RapidOCR v5 Hybrid (Server Det + EN Mobile Rec, `use_cls=False`, 1×)** | **93.3%** | **70/75** | 3,506 ms | Highest raw accuracy, ~1.5 s slower on CPU |
| **RapidOCR v5 Server (CH+EN, 1×)** | 82.7% | 62/75 | 6,304 ms | **Avoid** for English UI (`CH` recognizer misreads condensed glyphs) |

### Recommended Default Config
Use **PP-OCRv4 Mobile (EN)** with angle classification disabled (`Global.use_cls=False`):
- `en_PP-OCRv4_rec_mobile` handles `#` in `NAME#1234` tags better than v5.
- `Global.use_cls=False` saves ~300 ms per full frame with zero accuracy loss (game UI is always upright).

```python
from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

ocr = RapidOCR(
    params={
        "Global.use_det": True,
        "Global.use_cls": False,
        "Global.use_rec": True,
        "Det.ocr_version": OCRVersion.PPOCRV4,
        "Det.model_type": ModelType.MOBILE,
        "Det.lang_type": LangDet.EN,
        "Rec.ocr_version": OCRVersion.PPOCRV4,
        "Rec.model_type": ModelType.MOBILE,
        "Rec.lang_type": LangRec.EN,
    }
)
```

---

## 2. Skipping the Screenshot Phase (In-Memory Capture → RapidOCR)

Currently, `watch.py` spawns `ocr.ps1` (PowerShell + `System.Drawing.Bitmap` + `MemoryStream` BMP + `Windows.Media.Ocr.OcrEngine`). You can eliminate PowerShell, BMP encoding, and disk/stream round-trips completely by capturing directly into a **NumPy BGR array** with `mss` and passing it straight to `RapidOCR`.

### Install
```bash
pip install rapidocr onnxruntime mss opencv-python
# Optional Windows GPU acceleration (NVIDIA / AMD / Intel):
pip install onnxruntime-directml
```

### Drop-in `{t, x, y}` Adapter for `watch.py`
`watch.py`'s parsers (`parse_strip`, `parse_perf`, `parse_score`, `parse_rank`, `parse_team`, `parse_menu`, `parse_loading`, `parse_hud`) expect word-level dicts `{"t": str, "x": float, "y": float}` normalized to `(0.0..1.0)` of the full screen.

RapidOCR returns **line-level** boxes (`result.boxes`, 4 corner points) and strings (`result.txts`). Splitting multi-word lines proportionally across the box's horizontal span keeps all existing `watch.py` parsers working unchanged:

```python
import cv2
import mss
import numpy as np

sct = mss.mss()

def grab_region(region, monitor_idx=1):
    """Capture (x, y, w, h) relative to the target monitor directly into a BGR numpy array."""
    mon = sct.monitors[monitor_idx]
    rx, ry, rw, rh = region
    shot = sct.grab({"left": mon["left"] + rx, "top": mon["top"] + ry, "width": rw, "height": rh})
    # mss returns BGRA; drop alpha channel without copying/saving any file
    return np.asarray(shot)[:, :, :3]

def ocr_words(ocr, img_bgr, ox, oy, screen_w, screen_h, scale=1.0):
    """Run RapidOCR in-memory and emit watch.py-compatible {t, x, y} word dicts."""
    if scale != 1.0:
        img_bgr = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    res = ocr(img_bgr)
    if not res or not res.txts:
        return []

    words = []
    for box, text in zip(res.boxes, res.txts):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x0, x1 = min(xs) / scale, max(xs) / scale
        cy = ((min(ys) + max(ys)) / 2.0) / scale

        parts = text.split()
        if not parts:
            continue
        if len(parts) == 1:
            cx = (x0 + x1) / 2.0
            words.append({"t": parts[0], "x": round((ox + cx) / screen_w, 4), "y": round((oy + cy) / screen_h, 4)})
        else:
            total_chars = max(len(text), 1)
            cursor = 0
            for part in parts:
                idx = text.find(part, cursor)
                mid_frac = (idx + len(part) / 2.0) / total_chars
                cx = x0 + (x1 - x0) * mid_frac
                words.append({"t": part, "x": round((ox + cx) / screen_w, 4), "y": round((oy + cy) / screen_h, 4)})
                cursor = idx + len(part)
    return words
```

With this pattern:
- **Zero `.png`/`.bmp` files** touch disk (unless `--lean` saves a failed-read image for debugging).
- **Zero PowerShell subprocess** (`ocr.ps1` can be retired once ported).
- `grab_region()` takes **~2–5 ms** and can be kept in RAM for `watch.py`'s *"capture first, OCR afterwards"* queue.

---

## 3. Performance & Accuracy Tuning

### Performance
1. **Crop to `watch.py`'s existing regions** (`STRIP`, `MENUCORNER`, `HUDTIME`, `MYCARD`, `MYROW`, `TABREG`, `RANKBOX`) instead of full 16:9 frames. Full-frame CPU inference takes ~2.0 s, while small strips (`1740×50`, `140×40`, `650×155`) run in a fraction of that time.
2. **Keep `Global.use_cls=False`** — saves ~300 ms per call.
3. **Use DirectML on Windows** (`onnxruntime-directml`) if you want sub-200 ms latency on full panels without requiring CUDA.
4. **Tune `Det.limit_side_len`** if you pass wide, short strips (`STRIP = 1740×50`): RapidOCR's default `limit_side_len=736` downscales wide strips; for `STRIP`, setting `Det.limit_side_len=1920` (or `960` at 1080p) preserves small header text sharpness.

### Accuracy on THE FINALS UI
1. **Keep `scale=1.0` on native 1080p+ crops, `1.5×–2.0×` only on tiny 720p/1024×576 text:** On 1024×576, `PP-OCRv4 Mobile` at `1×` beat `1.5×`/`2×` overall (`92.0%` vs `88.0%`). Upscale selectively only for tiny regions like `HUDTIME` (`140×40`) or `MYROW`.
2. **Watch out for highlighted white rows:** Your own row (`THE LIVE WIRES`, `LAMP_POST#0990`) is dark-on-white while all other rows are white-on-dark. `PP-OCRv4` handles both natively—avoid global binary thresholding across a multi-row table crop, as it will invert/destroy one of the two polarities.
3. **Clan tag boxes (`[BB74]`, `[GMAER]`):** The bordered box around clan tags can confuse single-line recognition. Keeping `parse_score`'s `is_me()` substring check or cropping the name column past the clan-tag box avoids false mismatches.
4. **Use `PP-OCRv5` only for `Det` (or `RS` screens) if needed:** `v5` `EN` mobile rec is strong on `RS` numbers (`17/17` on Tournament Result) but drops `#` more often than `v4`.

---

## 4. Curated Screens (`screens/`) & Existing Fixtures Map

| # | Curated Screen | Resolution | `watch.py` State / Parser | Existing JSON Fixtures (`../fixtures/`) |
|---:|---|---|---|---|
| 01 | `01_menu_idle.png` | 1920×1080 | `is_menu`, `parse_menu` (`'menu'`) | `menu_idle.json`, `menu.json` |
| 02 | `02_menu_queue.png` | 1920×1080 | `parse_menu` (`'queue'`), `parse_queue` | `menu_queue.json` |
| 03 | `03_loading_ranked.png` | 1920×1080 | `banner`, `parse_loading` (Ranked) | `load_ranked.json`, `menu_loading.json` |
| 04 | `04_loading_pointbreak.png` | 1920×1080 | `banner`, `parse_loading` (Point Break) | `load_pointbreak.json` |
| 05 | `05_loading_practice.png` | 1920×1080 | `banner`, `parse_loading` (Practice Range) | — |
| 06 | `06_hud_match.png` | 1919×1079 | `parse_hud` (Live match `5:45`) | `hud.json` |
| 07 | `07_hud_practice.png` | 1920×1080 | `parse_hud` (Practice Range `28:20`) | — |
| 08 | `08_team_performance.png` | 1919×1079 | `parse_strip` (`'team'`), `parse_team` | `ped.json`, `team2.json` |
| 09 | `09_tournament_result_ko.png` | 1919×1079 | `parse_round`, `parse_rank` (`-544 RS`) | `rank1.json`, `rank2.json`, `rank3.json` |
| 10 | `10_tournament_result_qualified.png` | 1919×1079 | `parse_round` (`QUALIFIED`, `ROUND 2/3`) | `strip_ranked_nomap.json` |
| 11 | `11_tournament_result_finalist.png` | 1899×911 | `parse_rank` (`+85 RS`, header cropped) | — |
| 12 | `12_after_personal_perf.png` | 1916×1078 | `parse_strip` (`'after'`), `parse_perf` | `perf.json`, `perf2.json`, `perf3.json`, `perf_partial.json`, `perf_ranked.json` |
| 13 | `13_after_scoreboard.png` | 1919×1079 | `parse_score` | `score.json`, `score2.json` |
| 14 | `14_after_progression.png` | 1919×1078 | `parse_prog` (`+XP`, `+FANS`) | `prog.json` |

### Remaining Screenshot Gaps
Only two states have JSON fixtures without a matching full-resolution PNG yet:
1. **After-Match `VICTORY` / `WINNERS` header** (covered by `win_strip.json`).
2. **After-Match Ranked Personal Performance** (`OBJECTIVE` in place of `ASSISTS`, covered by `perf_ranked.json`).

---

## 5. Non-Neural OpenCV Benchmark (`benchmark/benchmark_opencv.py`)

Tested pure OpenCV (`cv2.matchTemplate` + Otsu thresholding + connected-component glyph segmentation, leave-one-card-out across all 5 cards / 35 stat cells on `08_team_performance.png`) against RapidOCR on `MYCARD`:

| Method | Accuracy | Latency (1 Card / 7 Stats) | Notes |
|---|---:|---:|---|
| **OpenCV Template Matching** | 74.3% (26/35) | **5.58 ms** | ~100× faster, but breaks on translucent red background streaks (`3,489` → `3,97`, `6,759` → `6,159`) and cannot read arbitrary player names |
| **OpenCV Header Cue (`matchTemplate`)** | — | **1.79 ms** | `score=1.000` for fixed UI labels (`SUMMARY`) |
| **RapidOCR v4 Mobile (`use_cls=False`)** | **100.0% (7/7)** | **543.2 ms** | Handles translucent backgrounds & slanted fonts cleanly |

**Takeaway:** Keep **RapidOCR** for reading stats and text. If you want maximum polling speed, **OpenCV `matchTemplate` (~1.8 ms)** is a great lightweight **trigger/cue** to detect fixed UI headers (`PLAY`, `CANCEL`, `SUMMARY`, `DEFEATED`) before running RapidOCR.

