import asyncio
import glob
import os
import re
import time
from dataclasses import dataclass
from typing import Callable, List, Tuple

import cv2
import numpy as np
import winocr
from PIL import Image
from rapidocr import EngineType, LangDet, LangRec, ModelType, OCRVersion, RapidOCR

UPLOAD_DIR = os.environ.get("BENCH_IMAGES", ".")  # folder holding the screenshots named below

# Representative screenshots and ground-truth tokens we expect to extract cleanly
TEST_CASES = [
    (
        "media_1797797648756_5101cb58.jpg",
        "Scoreboard (TDM)",
        [
            "DEFEATED",
            "TEAM DEATHMATCH",
            "SYS$HORIZON",
            "THE SOCIALITES",
            "THE ULTRA-RARES",
            "$20,000",
            "LAMP_POST#0990",
            "NOFATEAMATEUR#1041",
            "TAY#2829",
            "MREGG#9104",
            "MASTERQUEF#5632",
            "SHOKKEI#3308",
            "XERVY#6767",
            "REBTHEREBEL#0688",
            "FAMOUSCAKE#1867",
            "HEDGEHOG#0468",
            "9,420",
            "6,759",
            "8,926",
            "10,226",
            "2,302",
        ],
    ),
    (
        "media_1797797637338_87463bfc.jpg",
        "Tournament Result",
        [
            "SUMMARY",
            "THE RETROS",
            "6TH PLACE IN THE TOURNAMENT",
            "$5,494",
            "1/3",
            "IDEAL",
            "THE JET SETTERS",
            "69,881 RS",
            "72,444 RS",
            "65,775 RS",
            "67,014 RS",
            "65,589 RS",
            "63,278 RS",
            "63,389 RS",
            "60,519 RS",
            "19,624 RS",
            "-544 RS",
        ],
    ),
    (
        "media_1797797652237_bb9e64c5.jpg",
        "Team Performance",
        [
            "ELIMINATED",
            "MREGG",
            "TAY",
            "LAMP_POST",
            "MASTERQUEF",
            "NOFATEAMATEUR",
            "9,257",
            "15,662",
            "38,035",
            "9,420",
            "2,302",
        ],
    ),
    (
        "media_1797797645555_c24fb0f6.jpg",
        "Personal Performance",
        [
            "DEFEATED",
            "ELIMINATIONS",
            "19",
            "DAMAGE",
            "4,057",
            "1.46",
            "1.23",
            "1.58",
            "RESPECTABLE",
        ],
    ),
    (
        "media_1797797600498_790a8d8c.jpg",
        "Lobby",
        [
            "Lamp_Post",
            "950",
            "3 / 3",
            "45 / 45",
            "3,598 / 15,000",
            "QUICK CASH",
            "10 / 20",
        ],
    ),
    (
        "media_1797797607771_5afc6546.jpg",
        "Loading Screen (Bernal)",
        [
            "BERNAL",
            "STANDARD ISSUE",
            "CLEAR NIGHT",
            "1:00 AM",
            "RANKED TOURNAMENT",
            "FIND A VAULT",
            "DEPOSIT A CASHBOX",
            "DEFEND THE CASHOUT",
            "DIAMOND 1",
            "53081",
        ],
    ),
]


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).upper()


def token_found(token: str, full_text: str) -> bool:
    t = normalize(token)
    ft = normalize(full_text)
    if t in ft:
        return True
    # Also check with spaces removed (OCR sometimes drops/adds spaces around / or ,)
    t_ns = t.replace(" ", "")
    ft_ns = ft.replace(" ", "")
    return t_ns in ft_ns


async def run_winocr(img_bgr: np.ndarray) -> str:
    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(img_rgb)
    res = await winocr.recognize_pil(pil_img, "en")
    lines = [line.text for line in res.lines]
    return "\n".join(lines)


def run_rapidocr(engine: RapidOCR, img_bgr: np.ndarray) -> str:
    res = engine(img_bgr)
    if res is None or res.txts is None:
        return ""
    return "\n".join(res.txts)


def upscale(img_bgr: np.ndarray, scale: float) -> np.ndarray:
    if scale == 1.0:
        return img_bgr
    return cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def build_rapidocr_configs():
    configs = []
    specs = [
        ("RapidOCR v4 Mobile (EN)", OCRVersion.PPOCRV4, ModelType.MOBILE, OCRVersion.PPOCRV4, ModelType.MOBILE, LangDet.EN, LangRec.EN),
        ("RapidOCR v5 Mobile (EN)", OCRVersion.PPOCRV5, ModelType.MOBILE, OCRVersion.PPOCRV5, ModelType.MOBILE, LangDet.CH, LangRec.EN),
        ("RapidOCR v5 Hybrid (SrvDet+ENRec)", OCRVersion.PPOCRV5, ModelType.SERVER, OCRVersion.PPOCRV5, ModelType.MOBILE, LangDet.CH, LangRec.EN),
        ("RapidOCR v5 Server (CH+EN)", OCRVersion.PPOCRV5, ModelType.SERVER, OCRVersion.PPOCRV5, ModelType.SERVER, LangDet.CH, LangRec.CH),
    ]
    for name, dver, dmtype, rver, rmtype, dlang, rlang in specs:
        try:
            eng = RapidOCR(
                params={
                    "Det.ocr_version": dver,
                    "Det.model_type": dmtype,
                    "Rec.ocr_version": rver,
                    "Rec.model_type": rmtype,
                    "Det.lang_type": dlang,
                    "Rec.lang_type": rlang,
                }
            )
            configs.append((name, eng))
        except Exception as e:
            print(f"[WARN] Could not init {name}: {e}")
    return configs


async def benchmark():
    print("Initializing engines (downloading models if first run)...")
    rapid_engines = build_rapidocr_configs()

    # Warmup RapidOCR
    sample_img = cv2.imread(os.path.join(UPLOAD_DIR, TEST_CASES[0][0]))
    for _, eng in rapid_engines:
        _ = eng(sample_img)
    _ = await run_winocr(sample_img)

    runners: List[Tuple[str, float, Callable]] = [
        ("WinOCR (1x)", 1.0, lambda img: asyncio.run(run_winocr(img))),
        ("WinOCR (2x)", 2.0, lambda img: asyncio.run(run_winocr(img))),
    ]
    for name, eng in rapid_engines:
        runners.append((f"{name} (1x)", 1.0, lambda img, e=eng: run_rapidocr(e, img)))
        runners.append((f"{name} (2x)", 2.0, lambda img, e=eng: run_rapidocr(e, img)))

    # Note: we are inside async def benchmark(), so use await for winocr directly
    results_summary = []

    for label, scale, _ in runners:
        total_tokens = 0
        matched_tokens = 0
        latencies = []
        per_screen = []

        for fname, screen_name, tokens in TEST_CASES:
            path = os.path.join(UPLOAD_DIR, fname)
            img = cv2.imread(path)
            proc_img = upscale(img, scale)

            t0 = time.perf_counter()
            if label.startswith("WinOCR"):
                txt = await run_winocr(proc_img)
            else:
                # find matching engine
                eng_name = label.rsplit(" (", 1)[0]
                eng = dict(rapid_engines)[eng_name]
                txt = run_rapidocr(eng, proc_img)
            dt = (time.perf_counter() - t0) * 1000.0
            latencies.append(dt)

            hits = sum(1 for tok in tokens if token_found(tok, txt))
            misses = [tok for tok in tokens if not token_found(tok, txt)]
            total_tokens += len(tokens)
            matched_tokens += hits
            per_screen.append((screen_name, hits, len(tokens), dt, misses))

        acc = (matched_tokens / total_tokens) * 100.0
        avg_ms = sum(latencies) / len(latencies)
        results_summary.append((label, acc, matched_tokens, total_tokens, avg_ms, per_screen))

    print("\n=== FULL-IMAGE BENCHMARK (6 screenshots, 88 ground-truth tokens) ===")
    print(f"{'Engine':<28} | {'Accuracy':>9} | {'Matched':>9} | {'Avg ms':>8}")
    print("-" * 64)
    for label, acc, hits, tot, avg_ms, _ in results_summary:
        print(f"{label:<28} | {acc:8.1f}% | {hits:>4}/{tot:<4} | {avg_ms:7.1f} ms")

    print("\n=== SAMPLE MISSES ON SCOREBOARD & TOURNAMENT ===")
    for label, acc, hits, tot, avg_ms, per_screen in results_summary:
        sb = per_screen[0]
        tr = per_screen[1]
        print(f"\n[{label}] Scoreboard {sb[1]}/{sb[2]} ({sb[3]:.0f}ms) | Tournament {tr[1]}/{tr[2]} ({tr[3]:.0f}ms)")
        if sb[4]:
            print(f"  Scoreboard misses: {sb[4]}")
        if tr[4]:
            print(f"  Tournament misses: {tr[4]}")


if __name__ == "__main__":
    asyncio.run(benchmark())
