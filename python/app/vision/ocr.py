# python/app/vision/ocr.py
from __future__ import annotations
from typing import List, Tuple, Dict, Any
from paddleocr import PaddleOCR
import threading

_lock = threading.Lock()
_ocr_instances: Dict[str, PaddleOCR] = {}

def get_ocr(lang: str = "en") -> PaddleOCR:
    global _ocr_instances
    key = f"paddle:{lang}"
    if key in _ocr_instances:
        return _ocr_instances[key]
    with _lock:
        if key in _ocr_instances:
            return _ocr_instances[key]
        # Use det+rec for full pipeline; set use_angle_cls=True for rotated text
        ocr = PaddleOCR(use_angle_cls=True, lang=lang, show_log=False)
        _ocr_instances[key] = ocr
        return ocr

def ocr_text(image_bgr) -> List[Dict[str, Any]]:
    # Returns list of {box: [(x,y)*4], text: str, score: float}
    ocr = get_ocr("en")
    result = ocr.ocr(image_bgr, cls=True)
    spans = []
    for line in result or []:
        for box, (txt, score) in line:
            spans.append({"box": box, "text": txt, "score": float(score)})
    return spans
