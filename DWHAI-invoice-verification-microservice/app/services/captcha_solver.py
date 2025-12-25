"""
Unified captcha solving service with multiple solver strategies
"""

import asyncio
import base64
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional, Tuple

from app.config.settings import settings
from app.utils.exceptions import CaptchaSolvingException, RetryExhaustedException
from app.utils.logger import setup_logger

# Optional imports for different solvers
try:
    import cv2  # type: ignore
    import numpy as np  # type: ignore

    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

try:
    from openai import AsyncOpenAI

    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

try:
    from PIL import Image

    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

try:
    import pytesseract  # type: ignore

    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False

try:
    import easyocr  # type: ignore

    EASYOCR_AVAILABLE = True
except ImportError:
    EASYOCR_AVAILABLE = False

try:
    from paddleocr import PaddleOCR  # type: ignore

    PADDLEOCR_AVAILABLE = True
except ImportError:
    PADDLEOCR_AVAILABLE = False

logger = setup_logger(__name__)


# ============================================
# Abstract Base Solver
# ============================================


class BaseCaptchaSolver(ABC):
    """Abstract base class for captcha solvers"""

    @abstractmethod
    async def solve(self, image_path: str) -> str:
        """Solve captcha from image path"""
        pass

    @abstractmethod
    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """Solve captcha from image bytes"""
        pass

    def validate_result(
        self, result: str, min_length: int = 4, max_length: int = 10
    ) -> Tuple[bool, str]:
        """
        Validate captcha result

        Returns:
            Tuple[is_valid, reason]
        """
        if not result:
            return False, "Empty result"

        if len(result) < min_length:
            return False, f"Too short (length: {len(result)}, min: {min_length})"

        if len(result) > max_length:
            return False, f"Too long (length: {len(result)}, max: {max_length})"

        if not result.isalnum():
            return False, "Contains non-alphanumeric characters"

        return True, "Valid"


# ============================================
# OpenAI Solver (Paid)
# ============================================


class OpenAICaptchaSolver(BaseCaptchaSolver):
    """Solves captcha using OpenAI GPT-4o Vision (Paid)"""

    def __init__(self) -> None:
        if not OPENAI_AVAILABLE:
            raise CaptchaSolvingException(
                "OpenAI not installed. Install with: pip install openai"
            )
        self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self.model = settings.OPENAI_MODEL
        self.max_tokens = settings.CAPTCHA_MAX_TOKENS

    async def solve(self, image_path: str) -> str:
        """Solve captcha from image file"""
        if not Path(image_path).exists():
            raise CaptchaSolvingException(f"Image not found: {image_path}")

        with open(image_path, "rb") as f:
            image_bytes = f.read()

        return await self.solve_from_bytes(image_bytes)

    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """Solve captcha from image bytes"""
        try:
            image_data = base64.b64encode(image_bytes).decode("utf-8")

            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert OCR tool specialized in reading captcha text. Return ONLY the exact characters you see, with no explanation or formatting. Pay special attention to distinguish between similar characters like 0/O, 1/I/l, 8/B, 9/g, 5/S, 2/Z.",
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Read the exact text/numbers in this captcha image. The captcha may contain both letters and numbers. Return only the characters, nothing else. Be very careful with numbers vs letters (like 9 vs g, 8 vs B, 0 vs O).",
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{image_data}"
                                },
                            },
                        ],
                    },
                ],
                max_tokens=self.max_tokens,
            )

            content = response.choices[0].message.content
            if not content:
                raise CaptchaSolvingException("Empty response from OpenAI")

            captcha_code = content.strip()
            logger.info(f"OpenAI solved: {captcha_code}")
            return captcha_code

        except Exception as e:
            logger.error(f"OpenAI solver failed: {e}")
            raise CaptchaSolvingException(f"OpenAI failed: {e}")


# ============================================
# Tesseract Solver (Free)
# ============================================


class TesseractCaptchaSolver(BaseCaptchaSolver):
    """Solves captcha using Tesseract OCR (Free)"""

    def __init__(self) -> None:
        if not PYTESSERACT_AVAILABLE:
            raise CaptchaSolvingException(
                "Tesseract not installed. Install with: pip install pytesseract"
            )
        if not CV2_AVAILABLE:
            raise CaptchaSolvingException(
                "OpenCV not installed. Install with: pip install opencv-python"
            )
        if not PIL_AVAILABLE:
            raise CaptchaSolvingException(
                "Pillow not installed. Install with: pip install pillow"
            )

    def _preprocess_image(self, image: Any) -> Any:
        """Preprocess image for better OCR"""
        img_array = np.array(image)

        # Convert to grayscale
        gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)

        # Resize for better OCR
        scale = 2
        width = int(gray.shape[1] * scale)
        height = int(gray.shape[0] * scale)
        resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_CUBIC)

        # Apply threshold
        _, thresh = cv2.threshold(resized, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Remove noise
        denoised = cv2.fastNlMeansDenoising(thresh, None, 10, 7, 21)

        # Morphological operations
        kernel = np.ones((2, 2), np.uint8)
        morph = cv2.morphologyEx(denoised, cv2.MORPH_CLOSE, kernel)

        from PIL import Image

        return Image.fromarray(morph)

    async def solve(self, image_path: str) -> str:
        """Solve captcha from image file"""
        if not Path(image_path).exists():
            raise CaptchaSolvingException(f"Image not found: {image_path}")

        try:
            from PIL import Image

            image = Image.open(image_path)
            processed = self._preprocess_image(image)

            custom_config = r"--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            text = pytesseract.image_to_string(processed, config=custom_config)

            result = "".join(c for c in text if c.isalnum()).strip()

            if not result:
                raise CaptchaSolvingException("Tesseract returned empty result")

            logger.info(f"Tesseract solved: {result}")
            return result

        except Exception as e:
            logger.error(f"Tesseract solver failed: {e}")
            raise CaptchaSolvingException(f"Tesseract failed: {e}")

    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """Solve captcha from image bytes"""
        try:
            import io

            from PIL import Image

            image = Image.open(io.BytesIO(image_bytes))
            processed = self._preprocess_image(image)

            custom_config = r"--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            text = pytesseract.image_to_string(processed, config=custom_config)

            result = "".join(c for c in text if c.isalnum()).strip()

            if not result:
                raise CaptchaSolvingException("Tesseract returned empty result")

            logger.info(f"Tesseract solved from bytes: {result}")
            return result

        except Exception as e:
            logger.error(f"Tesseract solver failed: {e}")
            raise CaptchaSolvingException(f"Tesseract failed: {e}")


# ============================================
# EasyOCR Solver (Free)
# ============================================


class EasyOCRCaptchaSolver(BaseCaptchaSolver):
    """Solves captcha using EasyOCR (Free) with preprocessing"""

    def __init__(self) -> None:
        if not EASYOCR_AVAILABLE:
            raise CaptchaSolvingException(
                "EasyOCR not installed. Install with: pip install easyocr"
            )
        self.reader = easyocr.Reader(["en"], gpu=False)

    def _preprocess_image(self, image_path: str) -> Any:
        """Preprocess image for better OCR accuracy"""
        if not CV2_AVAILABLE or not PIL_AVAILABLE:
            return image_path

        try:
            from PIL import Image

            # Load image
            image = Image.open(image_path)
            img_array = np.array(image)

            # Convert to grayscale
            if len(img_array.shape) == 3:
                gray = cv2.cvtColor(img_array, cv2.COLOR_RGB2GRAY)
            else:
                gray = img_array

            # Resize for better OCR (scale up 2x)
            scale = 2
            width = int(gray.shape[1] * scale)
            height = int(gray.shape[0] * scale)
            resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_CUBIC)

            # Enhance contrast
            enhanced = cv2.equalizeHist(resized)

            # Apply adaptive threshold
            thresh = cv2.adaptiveThreshold(
                enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
            )

            # Denoise
            denoised = cv2.fastNlMeansDenoising(thresh, None, 10, 7, 21)

            # Morphological operations to clean up
            kernel = np.ones((2, 2), np.uint8)
            morph = cv2.morphologyEx(denoised, cv2.MORPH_CLOSE, kernel)

            return morph

        except Exception as e:
            logger.warning(f"Preprocessing failed, using original image: {e}")
            return image_path

    async def solve(self, image_path: str) -> str:
        """Solve captcha from image file"""
        if not Path(image_path).exists():
            raise CaptchaSolvingException(f"Image not found: {image_path}")

        try:
            # Try with preprocessing
            processed_img = self._preprocess_image(image_path)

            results = self.reader.readtext(
                processed_img,
                detail=0,
                paragraph=False,
                contrast_ths=0.1,
                adjust_contrast=0.5,
                allowlist="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
            )

            # EasyOCR returns list of strings
            text = "".join(str(r) for r in results).strip()
            result = "".join(c for c in text if c.isalnum())

            if not result:
                raise CaptchaSolvingException("EasyOCR returned empty result")

            logger.info(f"EasyOCR solved: {result}")
            return result

        except Exception as e:
            logger.error(f"EasyOCR solver failed: {e}")
            raise CaptchaSolvingException(f"EasyOCR failed: {e}")

    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """Solve captcha from image bytes"""
        try:
            import io

            import numpy as np
            from PIL import Image

            image = Image.open(io.BytesIO(image_bytes))
            img_array = np.array(image)

            results = self.reader.readtext(
                img_array,
                detail=0,
                paragraph=False,
                contrast_ths=0.1,
                adjust_contrast=0.5,
                allowlist="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
            )

            text = "".join(str(r) for r in results).strip()
            result = "".join(c for c in text if c.isalnum())

            if not result:
                raise CaptchaSolvingException("EasyOCR returned empty result")

            logger.info(f"EasyOCR solved from bytes: {result}")
            return result

        except Exception as e:
            logger.error(f"EasyOCR solver failed: {e}")
            raise CaptchaSolvingException(f"EasyOCR failed: {e}")


# ============================================
# PaddleOCR Solver (Free)
# ============================================


class PaddleOCRCaptchaSolver(BaseCaptchaSolver):
    """
    Solves captcha using PaddleOCR (Free, high accuracy for English text)

    Features:
    - High accuracy for captcha recognition
    - Returns confidence score for quality validation
    - Fast inference after model loading
    """

    def __init__(self) -> None:
        if not PADDLEOCR_AVAILABLE:
            raise CaptchaSolvingException(
                "PaddleOCR not installed. Install with: pip install paddleocr"
            )
        if not CV2_AVAILABLE:
            raise CaptchaSolvingException(
                "OpenCV not installed. Install with: pip install opencv-python"
            )

        # Disable model source check to avoid connection issues
        os.environ["DISABLE_MODEL_SOURCE_CHECK"] = "True"

        # Initialize PaddleOCR with English language
        self.ocr = PaddleOCR(
            lang="en",
            use_textline_orientation=False,
        )

        # Minimum confidence score threshold
        self.min_score_threshold = 0.7

        logger.info("PaddleOCR solver initialized with min_score=0.7")

    def _preprocess_image(self, img_array: Any) -> Any:
        """
        Preprocess image for better OCR accuracy

        Args:
            img_array: numpy array of image

        Returns:
            Preprocessed image array
        """
        try:
            # Convert to grayscale if needed
            if len(img_array.shape) == 3:
                gray = cv2.cvtColor(img_array, cv2.COLOR_BGR2GRAY)
            else:
                gray = img_array

            # Resize for better recognition (scale up 2x)
            scale = 2
            width = int(gray.shape[1] * scale)
            height = int(gray.shape[0] * scale)
            resized = cv2.resize(gray, (width, height), interpolation=cv2.INTER_CUBIC)

            # Enhance contrast
            enhanced = cv2.equalizeHist(resized)

            # Apply adaptive threshold to handle varying lighting
            thresh = cv2.adaptiveThreshold(
                enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
            )

            # Denoise to remove artifacts
            denoised = cv2.fastNlMeansDenoising(thresh, None, 10, 7, 21)

            return denoised

        except Exception as e:
            logger.warning(f"Preprocessing failed, using original: {e}")
            return img_array

    def _extract_best_result(self, ocr_result: Any) -> Tuple[str, float]:
        """
        Extract text and confidence score from PaddleOCR result

        Args:
            ocr_result: Raw result from PaddleOCR

        Returns:
            Tuple of (text, confidence_score)
        """
        try:
            if not ocr_result or len(ocr_result) == 0:
                return "", 0.0

            # PaddleOCR returns list of results
            # Each result contains: [detection_box, (text, confidence)]
            texts = []
            scores = []

            for line in ocr_result:
                if isinstance(line, list) and len(line) >= 2:
                    # Format: [box, (text, score)]
                    text_info = line[1]
                    if isinstance(text_info, (list, tuple)) and len(text_info) >= 2:
                        text, score = text_info[0], text_info[1]
                        texts.append(str(text))
                        scores.append(float(score))

            # Alternative format: result[0]['rec_texts'] and result[0]['rec_scores']
            if not texts and isinstance(ocr_result, list) and len(ocr_result) > 0:
                first_result = ocr_result[0]
                if isinstance(first_result, dict):
                    texts = first_result.get("rec_texts", [])
                    scores = first_result.get("rec_scores", [])

            if not texts:
                return "", 0.0

            # Combine all texts and take average score
            combined_text = "".join(texts)
            avg_score = sum(scores) / len(scores) if scores else 0.0

            # Clean text: keep only alphanumeric
            clean_text = "".join(c for c in combined_text if c.isalnum())

            return clean_text, avg_score

        except Exception as e:
            logger.error(f"Error extracting PaddleOCR result: {e}")
            return "", 0.0

    async def solve(self, image_path: str) -> str:
        """
        Solve captcha from image file

        Args:
            image_path: Path to captcha image

        Returns:
            Captcha text

        Raises:
            CaptchaSolvingException: If confidence score < 0.7 or solving fails
        """
        if not Path(image_path).exists():
            raise CaptchaSolvingException(f"Image not found: {image_path}")

        try:
            # Read image
            img = cv2.imread(image_path)
            if img is None:
                raise CaptchaSolvingException(f"Cannot read image: {image_path}")

            # Preprocess for better accuracy
            processed_img = self._preprocess_image(img)

            # Run OCR
            result = self.ocr.predict(processed_img)

            # Extract text and score
            text, score = self._extract_best_result(result)

            logger.info(f"PaddleOCR result: text='{text}', confidence={score:.3f}")

            # Validate confidence score
            if score < self.min_score_threshold:
                raise CaptchaSolvingException(
                    f"Low confidence score: {score:.3f} < {self.min_score_threshold}. "
                    f"Text: '{text}'. Need to refresh captcha."
                )

            if not text:
                raise CaptchaSolvingException("PaddleOCR returned empty text")

            logger.info(f"PaddleOCR solved: '{text}' (score: {score:.3f})")
            return text

        except CaptchaSolvingException:
            raise
        except Exception as e:
            logger.error(f"PaddleOCR solver failed: {e}")
            raise CaptchaSolvingException(f"PaddleOCR failed: {e}")

    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """
        Solve captcha from image bytes

        Args:
            image_bytes: Image data as bytes

        Returns:
            Captcha text

        Raises:
            CaptchaSolvingException: If confidence score < 0.7 or solving fails
        """
        try:
            import numpy as np

            # Convert bytes to numpy array
            nparr = np.frombuffer(image_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

            if img is None:
                raise CaptchaSolvingException("Cannot decode image from bytes")

            # Preprocess
            processed_img = self._preprocess_image(img)

            # Run OCR
            result = self.ocr.predict(processed_img)

            # Extract text and score
            text, score = self._extract_best_result(result)

            logger.info(
                f"PaddleOCR result from bytes: text='{text}', confidence={score:.3f}"
            )

            # Validate confidence score
            if score < self.min_score_threshold:
                raise CaptchaSolvingException(
                    f"Low confidence score: {score:.3f} < {self.min_score_threshold}. "
                    f"Text: '{text}'. Need to refresh captcha."
                )

            if not text:
                raise CaptchaSolvingException("PaddleOCR returned empty text")

            logger.info(f"PaddleOCR solved from bytes: '{text}' (score: {score:.3f})")
            return text

        except CaptchaSolvingException:
            raise
        except Exception as e:
            logger.error(f"PaddleOCR solver failed: {e}")
            raise CaptchaSolvingException(f"PaddleOCR failed: {e}")


# ============================================
# Manual Input Solver (Free)
# ============================================


class ManualCaptchaSolver(BaseCaptchaSolver):
    """Manual captcha solver for development/testing"""

    async def solve(self, image_path: str) -> str:
        """Display image and wait for manual input"""
        try:
            from PIL import Image

            image = Image.open(image_path)
            image.show()

            print("\n" + "=" * 50)
            print("MANUAL CAPTCHA SOLVER")
            print("=" * 50)
            print(f"Image: {image_path}")
            result = input("Enter captcha text: ").strip()

            logger.info(f"Manual input: {result}")
            return result

        except Exception as e:
            logger.error(f"Manual solver failed: {e}")
            raise CaptchaSolvingException(f"Manual input failed: {e}")

    async def solve_from_bytes(self, image_bytes: bytes) -> str:
        """Display image from bytes and wait for manual input"""
        try:
            import io

            from PIL import Image

            image = Image.open(io.BytesIO(image_bytes))
            image.show()

            print("\n" + "=" * 50)
            print("MANUAL CAPTCHA SOLVER")
            print("=" * 50)
            result = input("Enter captcha text: ").strip()

            logger.info(f"Manual input: {result}")
            return result

        except Exception as e:
            logger.error(f"Manual solver failed: {e}")
            raise CaptchaSolvingException(f"Manual input failed: {e}")


# ============================================
# Main Captcha Solver Service
# ============================================


class CaptchaSolverService:
    """
    Unified captcha solver with multiple strategies and smart fallback
    """

    def __init__(self, strategy: Optional[str] = None) -> None:
        """
        Initialize captcha solver

        Args:
            strategy: Solver strategy (if None, reads from settings)
                - "openai": Use OpenAI GPT-4o (paid, most accurate)
                - "tesseract": Use Tesseract OCR (free, fast)
                - "easyocr": Use EasyOCR (free, accurate but slower)
                - "paddleocr": Free, slower, high accuracy (70-90%)
                - "manual": Manual input (for development)
                - "auto": Smart fallback (easyocr -> openai)
        """
        # Always prioritize settings over parameter
        if strategy is None:
            self.strategy: str = getattr(settings, "CAPTCHA_SOLVER_TYPE", "auto")
        else:
            self.strategy = strategy

        self.max_retries = settings.CAPTCHA_RETRY_ATTEMPTS

        logger.info(f"Initializing CaptchaSolver with strategy: {self.strategy}")

        # Initialize solvers based on strategy
        self.solvers: dict[str, BaseCaptchaSolver] = {}

        # For "auto" strategy, initialize available solvers in priority order
        if self.strategy == "auto":
            # Priority: paddleocr -> easyocr -> openai (free first, paid as fallback)
            for solver_name, solver_class in [
                ("paddleocr", PaddleOCRCaptchaSolver),
                ("easyocr", EasyOCRCaptchaSolver),
                ("openai", OpenAICaptchaSolver),
            ]:
                try:
                    self.solvers[solver_name] = solver_class()
                    logger.info(f"✓ {solver_name} solver initialized")
                except Exception as e:
                    logger.warning(f"✗ {solver_name} solver not available: {e}")

        # For specific strategy, only initialize that solver
        elif self.strategy == "openai":
            try:
                self.solvers["openai"] = OpenAICaptchaSolver()
                logger.info("✓ OpenAI solver initialized")
            except Exception as e:
                logger.error(f"✗ OpenAI solver failed: {e}")
                raise CaptchaSolvingException(f"OpenAI solver not available: {e}")

        elif self.strategy == "tesseract":
            try:
                self.solvers["tesseract"] = TesseractCaptchaSolver()
                logger.info("✓ Tesseract solver initialized")
            except Exception as e:
                logger.error(f"✗ Tesseract solver failed: {e}")
                raise CaptchaSolvingException(f"Tesseract solver not available: {e}")

        elif self.strategy == "easyocr":
            try:
                self.solvers["easyocr"] = EasyOCRCaptchaSolver()
                logger.info("✓ EasyOCR solver initialized")
            except Exception as e:
                logger.error(f"✗ EasyOCR solver failed: {e}")
                raise CaptchaSolvingException(f"EasyOCR solver not available: {e}")

        elif self.strategy == "paddleocr":
            try:
                self.solvers["paddleocr"] = PaddleOCRCaptchaSolver()
                logger.info("✓ PaddleOCR solver initialized")
            except Exception as e:
                logger.error(f"✗ PaddleOCR solver failed: {e}")
                raise CaptchaSolvingException(f"PaddleOCR solver not available: {e}")

        elif self.strategy == "manual":
            self.solvers["manual"] = ManualCaptchaSolver()
            logger.info("✓ Manual solver initialized")

        else:
            raise CaptchaSolvingException(
                f"Unknown strategy: {self.strategy}. "
                f"Valid options: openai, tesseract, easyocr, manual, auto"
            )

        if not self.solvers:
            raise CaptchaSolvingException(
                f"No captcha solvers available for strategy: {self.strategy}"
            )

        logger.info(
            f"CaptchaSolver ready with strategy: {self.strategy}, "
            f"available solvers: {list(self.solvers.keys())}"
        )

    def _get_solver_order(self) -> list[str]:
        """Get the order of solvers to try"""
        if self.strategy == "auto":
            # Try free solver first, then paid as fallback
            return ["easyocr", "openai"]
        else:
            return [self.strategy]

    async def solve_captcha(
        self, image_path: str, retry_count: int = 0
    ) -> Optional[str]:
        """
        Solve captcha from image file with retry logic and smart fallback

        Args:
            image_path: Path to captcha image
            retry_count: Current retry attempt

        Returns:
            Captcha code or None
        """
        if not Path(image_path).exists():
            raise CaptchaSolvingException(f"Image not found: {image_path}")

        solver_order = self._get_solver_order()

        # Track failed solvers to avoid retrying same solver
        failed_solvers: set[str] = set()

        for attempt in range(1, self.max_retries + 1):
            for solver_name in solver_order:
                # Skip if this solver already failed multiple times
                if solver_name in failed_solvers and attempt > 1:
                    continue

                solver = self.solvers.get(solver_name)
                if solver is None:
                    continue

                try:
                    logger.info(
                        f"Solving captcha from: {Path(image_path).name} "
                        f"(attempt {attempt}/{self.max_retries}, solver: {solver_name})"
                    )

                    result = await solver.solve(image_path)

                    # Validate result
                    is_valid, reason = solver.validate_result(
                        result, min_length=4, max_length=8
                    )

                    if is_valid:
                        logger.info(f"✓ Captcha solved with {solver_name}: {result}")

                        # If using auto strategy and easyocr succeeded, great!
                        # If easyocr failed before and now using openai, log it
                        if (
                            self.strategy == "auto"
                            and solver_name == "openai"
                            and "easyocr" in failed_solvers
                        ):
                            logger.info("⚠ EasyOCR failed, OpenAI fallback succeeded")

                        return result
                    else:
                        logger.warning(
                            f"Invalid result from {solver_name}: '{result}' - {reason}"
                        )
                        failed_solvers.add(solver_name)

                except CaptchaSolvingException as e:
                    logger.warning(f"{solver_name} failed: {e}")
                    failed_solvers.add(solver_name)
                    continue
                except Exception as e:
                    logger.error(f"Unexpected error with {solver_name}: {e}")
                    failed_solvers.add(solver_name)
                    continue

            # Wait before retry
            if attempt < self.max_retries:
                retry_delay = settings.RETRY_DELAY_SECONDS * attempt
                logger.warning(f"All solvers failed, retrying in {retry_delay}s...")
                await asyncio.sleep(retry_delay)

        # All attempts exhausted
        raise RetryExhaustedException(
            f"Failed to solve captcha after {self.max_retries} attempts with {len(failed_solvers)} solver(s)",
            details={
                "image_path": image_path,
                "solvers_tried": solver_order,
                "failed_solvers": list(failed_solvers),
            },
        )

    async def solve_captcha_from_bytes(
        self, image_bytes: bytes, retry_count: int = 0
    ) -> Optional[str]:
        """
        Solve captcha from image bytes with smart fallback

        Args:
            image_bytes: Image data as bytes
            retry_count: Current retry attempt

        Returns:
            Captcha code or None
        """
        solver_order = self._get_solver_order()
        failed_solvers: set[str] = set()

        for attempt in range(1, self.max_retries + 1):
            for solver_name in solver_order:
                if solver_name in failed_solvers and attempt > 1:
                    continue

                solver = self.solvers.get(solver_name)
                if solver is None:
                    continue

                try:
                    logger.info(
                        f"Solving captcha from bytes "
                        f"(attempt {attempt}/{self.max_retries}, solver: {solver_name})"
                    )

                    result = await solver.solve_from_bytes(image_bytes)

                    is_valid, reason = solver.validate_result(
                        result, min_length=4, max_length=8
                    )

                    if is_valid:
                        logger.info(f"✓ Captcha solved with {solver_name}: {result}")
                        return result
                    else:
                        logger.warning(
                            f"Invalid result from {solver_name}: '{result}' - {reason}"
                        )
                        failed_solvers.add(solver_name)

                except CaptchaSolvingException as e:
                    logger.warning(f"{solver_name} failed: {e}")
                    failed_solvers.add(solver_name)
                    continue
                except Exception as e:
                    logger.error(f"Unexpected error with {solver_name}: {e}")
                    failed_solvers.add(solver_name)
                    continue

            if attempt < self.max_retries:
                retry_delay = settings.RETRY_DELAY_SECONDS * attempt
                logger.warning(f"Retrying in {retry_delay}s...")
                await asyncio.sleep(retry_delay)

        raise RetryExhaustedException(
            f"Failed to solve captcha from bytes after {self.max_retries} attempts",
            details={
                "solvers_tried": solver_order,
                "failed_solvers": list(failed_solvers),
            },
        )

    async def health_check(self) -> bool:
        """Check if at least one solver is available"""
        return len(self.solvers) > 0
