import asyncio
import os
import time

import cv2
import winocr
from PIL import Image
from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

from benchmark_ocr import TEST_CASES, UPLOAD_DIR, normalize, token_found, upscale


async def run_winocr(img_bgr):
    pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    res = await winocr.recognize_pil(pil, "en")
    return "\n".join(l.text for l in res.lines)


async def main():
    v4_nocls = RapidOCR(
        params={
            "Global.use_det": True,
            "Global.use_cls": False,
            "Global.use_rec": True,
            "Det.ocr_version": OCRVersion.PPOCRV4,
            "Det.model_type": ModelType.MOBILE,
            "Rec.ocr_version": OCRVersion.PPOCRV4,
            "Rec.model_type": ModelType.MOBILE,
            "Det.lang_type": LangDet.EN,
            "Rec.lang_type": LangRec.EN,
        }
    )
    v5_hyb_nocls = RapidOCR(
        params={
            "Global.use_det": True,
            "Global.use_cls": False,
            "Global.use_rec": True,
            "Det.ocr_version": OCRVersion.PPOCRV5,
            "Det.model_type": ModelType.SERVER,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.model_type": ModelType.MOBILE,
            "Det.lang_type": LangDet.CH,
            "Rec.lang_type": LangRec.EN,
        }
    )

    sample = cv2.imread(os.path.join(UPLOAD_DIR, TEST_CASES[0][0]))
    _ = v4_nocls(sample)
    _ = v5_hyb_nocls(sample)

    for label, eng, scale in [
        ("RapidOCR v4 Mobile (no cls, 1x)", v4_nocls, 1.0),
        ("RapidOCR v4 Mobile (no cls, 1.5x)", v4_nocls, 1.5),
        ("RapidOCR v5 Hybrid (no cls, 1x)", v5_hyb_nocls, 1.0),
    ]:
        hits_tot, toks_tot, times = 0, 0, []
        for fname, _, tokens in TEST_CASES:
            img = upscale(cv2.imread(os.path.join(UPLOAD_DIR, fname)), scale)
            t0 = time.perf_counter()
            res = eng(img)
            dt = (time.perf_counter() - t0) * 1000.0
            times.append(dt)
            txt = "\n".join(res.txts) if res and res.txts else ""
            hits_tot += sum(1 for tok in tokens if token_found(tok, txt))
            toks_tot += len(tokens)
        print(f"{label:<36} | {100*hits_tot/toks_tot:5.1f}% ({hits_tot}/{toks_tot}) | {sum(times)/len(times):6.1f} ms")

    # Table-region crop test on Scoreboard (eliminates 3D/edge noise)
    sb_img = cv2.imread(os.path.join(UPLOAD_DIR, TEST_CASES[0][0]))
    h, w = sb_img.shape[:2]
    # Crop main scoreboard area (y: 0.0..0.78, x: 0.05..0.95)
    sb_crop = sb_img[0 : int(0.78 * h), int(0.05 * w) : int(0.95 * w)]
    sb_tokens = TEST_CASES[0][2]

    for scale in [1.0, 1.5, 2.0]:
        c = upscale(sb_crop, scale)
        t0 = time.perf_counter()
        res = v4_nocls(c)
        dt = (time.perf_counter() - t0) * 1000.0
        txt = "\n".join(res.txts) if res and res.txts else ""
        hits = sum(1 for tok in sb_tokens if token_found(tok, txt))
        print(f"Scoreboard crop v4 (no cls, {scale}x) | {hits}/{len(sb_tokens)} ({100*hits/len(sb_tokens):.1f}%) | {dt:.1f} ms")

        t0 = time.perf_counter()
        wtxt = await run_winocr(c)
        wdt = (time.perf_counter() - t0) * 1000.0
        whits = sum(1 for tok in sb_tokens if token_found(tok, wtxt))
        print(f"Scoreboard crop WinOCR ({scale}x)       | {whits}/{len(sb_tokens)} ({100*whits/len(sb_tokens):.1f}%) | {wdt:.1f} ms")


if __name__ == "__main__":
    asyncio.run(main())
