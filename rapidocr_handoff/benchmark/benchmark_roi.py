import asyncio
import os
import re
import time

import cv2
import numpy as np
import winocr
from PIL import Image
from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

UPLOAD_DIR = os.environ.get("BENCH_IMAGES", ".")  # folder holding the screenshots named below
SCOREBOARD_PATH = os.path.join(UPLOAD_DIR, "media_1797797648756_5101cb58.jpg")

# Normalized (x1, y1, x2, y2) boxes for the Scoreboard (1024x576)
# Each row's player name+tag region (excluding the clan tag box) and combat score cell
SCOREBOARD_ROIS = [
    ("Header", (0.05, 0.01, 0.35, 0.06), "DEFEATED TEAM DEATHMATCH / SYS$HORIZON"),
    ("Blue Team Score", (0.08, 0.33, 0.14, 0.38), "$0"),
    ("Red Team Score", (0.08, 0.67, 0.14, 0.72), "$20,000"),
    ("P1 Name", (0.195, 0.232, 0.35, 0.265), "LAMP_POST#0990"),
    ("P2 Name", (0.195, 0.267, 0.35, 0.298), "NOFATEAMATEUR#1041"),
    ("P3 Name", (0.195, 0.300, 0.35, 0.332), "TAY#2829"),
    ("P4 Name", (0.195, 0.334, 0.35, 0.366), "MREGG#9104"),
    ("P5 Name", (0.195, 0.368, 0.35, 0.400), "MASTERQUEF#5632"),
    ("P6 Name", (0.195, 0.573, 0.35, 0.606), "SHOKKEI#3308"),
    ("P7 Name", (0.195, 0.608, 0.35, 0.640), "XERVY#6767"),
    ("P8 Name", (0.195, 0.642, 0.35, 0.674), "REBTHEREBEL#0688"),
    ("P9 Name", (0.195, 0.676, 0.35, 0.708), "FAMOUSCAKE#1867"),
    ("P10 Name", (0.195, 0.710, 0.35, 0.742), "HEDGEHOG#0468"),
    ("P1 Combat", (0.63, 0.232, 0.71, 0.265), "9,420"),
    ("P2 Combat", (0.63, 0.267, 0.71, 0.298), "6,759"),
    ("P3 Combat", (0.63, 0.300, 0.71, 0.332), "8,926"),
    ("P4 Combat", (0.63, 0.334, 0.71, 0.366), "4,550"),
    ("P5 Combat", (0.63, 0.368, 0.71, 0.400), "3,489"),
    ("P6 Combat", (0.63, 0.573, 0.71, 0.606), "8,014"),
    ("P7 Combat", (0.63, 0.608, 0.71, 0.640), "9,797"),
    ("P8 Combat", (0.63, 0.642, 0.71, 0.674), "6,862"),
    ("P9 Combat", (0.63, 0.676, 0.71, 0.708), "10,226"),
    ("P10 Combat", (0.63, 0.710, 0.71, 0.742), "3,363"),
]


def crop_norm(img, box, scale=2.5):
    h, w = img.shape[:2]
    x1, y1, x2, y2 = int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)
    c = img[y1:y2, x1:x2]
    if scale != 1.0:
        c = cv2.resize(c, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return c


def norm_txt(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).upper()


async def winocr_crop(img_bgr):
    pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    res = await winocr.recognize_pil(pil, "en")
    return " ".join(l.text for l in res.lines).strip()


async def main():
    img = cv2.imread(SCOREBOARD_PATH)

    v4_rec_only = RapidOCR(
        params={
            "Global.use_det": False,
            "Global.use_cls": False,
            "Global.use_rec": True,
            "Rec.ocr_version": OCRVersion.PPOCRV4,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.lang_type": LangRec.EN,
        }
    )
    v5_rec_only = RapidOCR(
        params={
            "Global.use_det": False,
            "Global.use_cls": False,
            "Global.use_rec": True,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.lang_type": LangRec.EN,
        }
    )

    # Warmup
    _ = v4_rec_only(crop_norm(img, SCOREBOARD_ROIS[0][1], 2.5))
    _ = v5_rec_only(crop_norm(img, SCOREBOARD_ROIS[0][1], 2.5))
    _ = await winocr_crop(crop_norm(img, SCOREBOARD_ROIS[0][1], 2.5))

    for name, fn, is_async in [
        ("WinOCR (2.5x crops)", winocr_crop, True),
        ("RapidOCR v4 Mobile Rec-Only (2.5x crops)", lambda c: " ".join(v4_rec_only(c).txts or []), False),
        ("RapidOCR v5 Mobile Rec-Only (2.5x crops)", lambda c: " ".join(v5_rec_only(c).txts or []), False),
    ]:
        t0 = time.perf_counter()
        exact = 0
        misses = []
        for label, box, expected in SCOREBOARD_ROIS:
            c = crop_norm(img, box, 2.5)
            got = await fn(c) if is_async else fn(c)
            if norm_txt(expected) == norm_txt(got) or norm_txt(expected) in norm_txt(got):
                exact += 1
            else:
                misses.append((label, expected, got))
        total_ms = (time.perf_counter() - t0) * 1000.0
        print(f"\n{name}: {exact}/{len(SCOREBOARD_ROIS)} ({100*exact/len(SCOREBOARD_ROIS):.1f}%) | Total for 23 crops: {total_ms:.1f} ms ({total_ms/len(SCOREBOARD_ROIS):.1f} ms/crop)")
        for m in misses:
            print(f"  MISS {m[0]}: expected='{m[1]}' got='{m[2]}'")


if __name__ == "__main__":
    asyncio.run(main())
