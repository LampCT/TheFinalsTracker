import os
import re
import time
import cv2
import numpy as np
from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

SCREENS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "screens")
TEAM_PATH = os.path.join(SCREENS_DIR, "08_team_performance.png")

CARD_X = (0.175, 0.3375, 0.5, 0.662, 0.824)
ROWS = {
    "combat": 0.6446,
    "objective": 0.672,
    "support": 0.6995,
    "kills": 0.7257,
    "assists": 0.7535,
    "deaths": 0.7804,
    "revives": 0.808,
}

# Ground truth from 08_team_performance.png (5 cards)
GT_CARDS = [
    {"combat": "4,550", "objective": "0", "support": "400", "kills": "6", "assists": "6", "deaths": "10", "revives": "0"},
    {"combat": "8,926", "objective": "0", "support": "950", "kills": "12", "assists": "8", "deaths": "13", "revives": "0"},
    {"combat": "9,420", "objective": "0", "support": "0", "kills": "19", "assists": "0", "deaths": "13", "revives": "0"},
    {"combat": "3,489", "objective": "0", "support": "0", "kills": "3", "assists": "4", "deaths": "7", "revives": "0"},
    {"combat": "6,759", "objective": "0", "support": "2,302", "kills": "8", "assists": "11", "deaths": "14", "revives": "0"},
]


def extract_number_crop(img, cx, y_norm):
    h, w = img.shape[:2]
    # Right side of each card where the numeric value sits
    x1 = int((cx + 0.03) * w)
    x2 = int((cx + 0.078) * w)
    y1 = int((y_norm - 0.011) * h)
    y2 = int((y_norm + 0.011) * h)
    return img[y1:y2, x1:x2]


def binarize_for_glyphs(crop_bgr):
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    # Text is bright (white/gold) on dark translucent panel
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Ensure white glyphs on black background
    if np.mean(bw) > 127:
        bw = 255 - bw
    return bw


def segment_glyphs(bw):
    # Find connected components / external contours sorted left-to-right
    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    boxes = []
    for i in range(1, num_labels):
        x, y, w, h, area = stats[i]
        if h >= 5 and w >= 2 and area >= 8:
            boxes.append((x, y, w, h))
    boxes.sort(key=lambda b: b[0])
    # Merge vertically overlapping pieces (if any)
    merged = []
    for b in boxes:
        if merged and b[0] < merged[-1][0] + merged[-1][2] - 1:
            px, py, pw, ph = merged[-1]
            nx = min(px, b[0])
            ny = min(py, b[1])
            nx2 = max(px + pw, b[0] + b[2])
            ny2 = max(py + ph, b[1] + b[3])
            merged[-1] = (nx, ny, nx2 - nx, ny2 - ny)
        else:
            merged.append(b)
    return [bw[y : y + h, x : x + w] for (x, y, w, h) in merged]


def build_templates(img, exclude_card_idx):
    templates = {}  # char -> list of normalized 16x24 binary templates
    for ci, cx in enumerate(CARD_X):
        if ci == exclude_card_idx:
            continue
        for stat, y_norm in ROWS.items():
            gt = GT_CARDS[ci][stat]
            crop = extract_number_crop(img, cx, y_norm)
            bw = binarize_for_glyphs(crop)
            glyphs = segment_glyphs(bw)
            if len(glyphs) == len(gt):
                for ch, g in zip(gt, glyphs):
                    norm_g = cv2.resize(g, (16, 24), interpolation=cv2.INTER_AREA)
                    templates.setdefault(ch, []).append(norm_g)
    # Average templates per character
    avg_templates = {}
    for ch, imgs in templates.items():
        avg_templates[ch] = np.mean(imgs, axis=0).astype(np.float32)
    return avg_templates


def recognize_crop_opencv(crop_bgr, templates):
    bw = binarize_for_glyphs(crop_bgr)
    glyphs = segment_glyphs(bw)
    out = []
    for g in glyphs:
        norm_g = cv2.resize(g, (16, 24), interpolation=cv2.INTER_AREA).astype(np.float32)
        best_ch, best_score = "", -1.0
        for ch, tmpl in templates.items():
            # Normalized cross-correlation
            res = cv2.matchTemplate(norm_g, tmpl, cv2.TM_CCOEFF_NORMED)[0][0]
            if res > best_score:
                best_score = res
                best_ch = ch
        out.append(best_ch)
    return "".join(out)


def main():
    img = cv2.imread(TEAM_PATH)
    h, w = img.shape[:2]

    # 1. Leave-one-card-out OpenCV template matching benchmark across all 5 cards (35 stat cells)
    cv_hits, cv_total = 0, 0
    t0 = time.perf_counter()
    for test_ci in range(5):
        tmpls = build_templates(img, exclude_card_idx=test_ci)
        for stat, y_norm in ROWS.items():
            crop = extract_number_crop(img, CARD_X[test_ci], y_norm)
            pred = recognize_crop_opencv(crop, tmpls)
            gt = GT_CARDS[test_ci][stat]
            if pred == gt:
                cv_hits += 1
            else:
                print(f"  [OpenCV MISS] Card {test_ci} {stat}: gt='{gt}' pred='{pred}'")
            cv_total += 1
    cv_ms_all = (time.perf_counter() - t0) * 1000.0

    # Measure pure inference latency on 1 card (7 cells) with prebuilt templates
    tmpls_2 = build_templates(img, exclude_card_idx=2)
    t0 = time.perf_counter()
    for _ in range(20):
        for stat, y_norm in ROWS.items():
            crop = extract_number_crop(img, CARD_X[2], y_norm)
            _ = recognize_crop_opencv(crop, tmpls_2)
    cv_card_ms = ((time.perf_counter() - t0) * 1000.0) / 20.0

    # 2. RapidOCR v4 Mobile (EN, use_cls=False) on MYCARD (Card 2)
    rapid = RapidOCR(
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
    # MYCARD region from watch.py scaled to 1919x1079
    mycard = img[int(0.18 * h) : int(0.86 * h), int(0.42 * w) : int(0.58 * w)]
    _ = rapid(mycard)  # warmup
    t0 = time.perf_counter()
    res = rapid(mycard)
    rapid_card_ms = (time.perf_counter() - t0) * 1000.0
    rapid_txt = " ".join(res.txts) if res and res.txts else ""
    rapid_hits = sum(1 for v in GT_CARDS[2].values() if v in rapid_txt or v.replace(",", "") in rapid_txt.replace(",", ""))

    # 3. OpenCV matchTemplate for fast header/state detection (e.g. PLAY, SUMMARY, DEFEATED)
    # Crop 'SUMMARY' from 08_team_performance.png and search for it in full 1919x1079 frame
    sum_tmpl = cv2.cvtColor(img[10:50, 90:240], cv2.COLOR_BGR2GRAY)
    full_gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    top_strip = full_gray[0:70, 0:600]
    t0 = time.perf_counter()
    for _ in range(50):
        m = cv2.matchTemplate(top_strip, sum_tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(m)
    hdr_ms = ((time.perf_counter() - t0) * 1000.0) / 50.0

    print("\n=== NON-NEURAL OPENCV vs RAPIDOCR (08_team_performance.png) ===")
    print(f"OpenCV Template Matching (35 cells, leave-one-card-out): {cv_hits}/{cv_total} ({100*cv_hits/cv_total:.1f}%)")
    print(f"OpenCV Template Matching latency (1 card, 7 cells):       {cv_card_ms:.2f} ms")
    print(f"OpenCV Header Cue matchTemplate (top strip):             {hdr_ms:.2f} ms (score={max_val:.3f})")
    print(f"RapidOCR v4 Mobile (1 card MYCARD crop, 7 stats):        {rapid_hits}/7 ({100*rapid_hits/7:.1f}%) in {rapid_card_ms:.1f} ms")


if __name__ == "__main__":
    main()
