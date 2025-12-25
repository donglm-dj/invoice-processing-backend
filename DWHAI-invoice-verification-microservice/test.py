import cv2
from paddleocr import PaddleOCR

ocr = PaddleOCR(
    lang="en",
    use_textline_orientation=False,
)
img = cv2.imread("captcha_1765768207.912417.png")

result = ocr.predict(img)

print("Type:", type(result))
print("Length:", len(result))
print("Content:", result)

# Check format
# if result and len(result) > 0:
#     page = result[0]
#     if page and len(page) > 0:
#         first_line = page[0]
#         print("\nFirst line structure:")
#         print("  Type:", type(first_line))
#         print("  Length:", len(first_line))
#         print("  Content:", first_line)

print("OCR result:")
for text, score in zip(
    result[0]["rec_texts"],
    result[0]["rec_scores"],
):
    print(text, score)
