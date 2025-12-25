import os
from pathlib import Path

import cv2
from paddleocr import PaddleOCR  # type: ignore

os.environ["DISABLE_MODEL_SOURCE_CHECK"] = "True"

ocr = PaddleOCR(
    lang="en",
    use_textline_orientation=False,
)

BASE_DIR = Path(__file__).resolve().parent
img_path = BASE_DIR / "captcha.png"

img = cv2.imread(str(img_path))
assert img is not None, "Cannot read image"

result = ocr.predict(img)

print("OCR result:")
for text, score in zip(
    result[0]["rec_texts"],
    result[0]["rec_scores"],
):
    print(text, score)
