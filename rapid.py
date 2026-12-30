"""RapidOCR in this process: frames are captured straight into numpy arrays and read from RAM; nothing is written unless asked.
Needs: pip install rapidocr onnxruntime mss opencv-python-headless (onnxruntime has no wheel for Python 3.15 yet: use 3.13).
image=path reads from a screenshot file instead of the screen (tests, calibration)."""
import ctypes, threading
import cv2, mss, numpy as np
from rapidocr import LangDet, LangRec, ModelType, OCRVersion, RapidOCR

PAD = 16  # black border: text touching the crop edge is missed by the detector too

def engine():
    ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)  # below normal, like ocr.ps1: the game always comes first
    # PP-OCRv4 mobile EN, no angle classifier (the UI is upright): best accuracy/speed in the handoff benchmark, keeps '#' in NAME#1234
    return RapidOCR(params={"Global.use_cls": False, "Global.log_level": "error",
                            # 4 threads: 35% faster than 2 (perf page 685 vs 1045 ms); bigger rec batches were slower (measured, 16 cores)
                            "EngineConfig.onnxruntime.intra_op_num_threads": 4, "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                            "Det.ocr_version": OCRVersion.PPOCRV4, "Det.model_type": ModelType.MOBILE, "Det.lang_type": LangDet.EN,
                            "Det.limit_type": "max", "Det.limit_side_len": 2000,  # default min/736 blows a 140x40 crop up to 2576x736 (seconds per read)
                            "Rec.ocr_version": OCRVersion.PPOCRV4, "Rec.model_type": ModelType.MOBILE, "Rec.lang_type": LangRec.EN})

def save(img, path): cv2.imencode(".png", img)[1].tofile(path)  # tofile: paths with any characters

class Helper:
    def __init__(self, screen=-1, image=None):
        self.ocr, self.tl = engine(), threading.local()
        self.img = None if image is None else cv2.imdecode(np.fromfile(image, np.uint8), cv2.IMREAD_COLOR)
        mons = self.sct().monitors[1:]
        # shortcut: assumes mss lists monitors in Screen.AllScreens order (both come from EnumDisplayMonitors); -1 = the one at 0,0
        self.mon = mons[screen] if 0 <= screen < len(mons) else next((m for m in mons if m["left"] == m["top"] == 0), mons[0])
        self.res = (self.img.shape[1], self.img.shape[0]) if self.img is not None else (self.mon["width"], self.mon["height"])
        self.origin = (self.mon["left"], self.mon["top"])

    def sct(self):  # mss keeps GDI handles per thread: one instance per calling thread
        if not hasattr(self.tl, "s"): self.tl.s = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
        return self.tl.s

    def grab(self, x, y, w, h):
        """BGR pixels of a screen rectangle, in RAM (~7 ms for the 1740x50 header strip)"""
        if self.img is not None: return self.img[y:y + h, x:x + w]
        try: shot = self.sct().grab({"left": self.mon["left"] + x, "top": self.mon["top"] + y, "width": w, "height": h})
        except mss.exception.ScreenShotError as e: raise OSError(f"screen capture failed: {e}") from e  # secure desktop, UAC prompt: the watcher retries
        return cv2.cvtColor(np.frombuffer(shot.raw, np.uint8).reshape(h, w, 4), cv2.COLOR_BGRA2BGR)  # the one copy, straight from mss's buffer

    def pixels(self, pts):
        """(r, g, b) of several screen points from one grab of their bounding box"""
        x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
        b = self.grab(x0, y0, max(p[0] for p in pts) - x0 + 1, max(p[1] for p in pts) - y0 + 1)
        return [tuple(int(v) for v in b[y - y0, x - x0][::-1]) for x, y in pts]

    def words(self, img, ox=0, oy=0, bands=None):
        """[{t, x, y}] per word, centres normalized to the screen. Read at 1x: RapidOCR reads 1080p UI text best and fastest unscaled (14 screens).
        bands: (y, h) rows of img to read, the rest skipped: stacked with black gaps into one image, one OCR call, y mapped back"""
        offs = [(0, 0)]  # (y in the stacked image, y in img) where each band starts
        if bands:
            parts, offs, at = [], [], 0
            for y, h in bands: parts += [img[y:y + h], np.zeros((PAD, img.shape[1], 3), np.uint8)]; offs.append((at, y)); at += h + PAD
            img = np.vstack(parts[:-1])
        try: res = self.ocr(cv2.copyMakeBorder(img, PAD, PAD, PAD, PAD, cv2.BORDER_CONSTANT, value=(0, 0, 0)))
        except Exception as e: raise OSError(f"OCR failed: {e!r}") from e  # one bad frame is logged and retried, it does not stop the watcher
        W, H = self.res; out = []
        for box, text in zip(res.boxes if res.boxes is not None else (), res.txts or ()):
            x0, x1 = float(box[:, 0].min()), float(box[:, 0].max()); cy = float(box[:, 1].min() + box[:, 1].max()) / 2 - PAD
            at, y = max((o for o in offs if o[0] <= cy), default=offs[0]); cy += y - at
            cursor = 0
            for part in text.split():  # one line box -> words, each at its share of the line's width
                i = text.find(part, cursor); cursor = i + len(part)
                cx = x0 + (x1 - x0) * (i + len(part) / 2) / len(text)
                out.append({"t": part, "x": round((ox + cx - PAD) / W, 4), "y": round((oy + cy) / H, 4)})
        return out
