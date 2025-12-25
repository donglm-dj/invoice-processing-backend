"""
Helper Functions Module

Common utility functions for the invoice processing service
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import unicodedata
from dataclasses import asdict, is_dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from difflib import SequenceMatcher
from enum import Enum
from typing import Any, Callable, Dict, Iterable, List, Literal, Optional, Tuple, Union
from uuid import UUID, uuid4

import pandas as pd
from rapidfuzz import fuzz

# Type aliases for pandas merge parameters
MergeHow = Literal["left", "right", "outer", "inner", "cross"]
ValidationOptions = Literal[
    "one_to_one",
    "1:1",
    "one_to_many",
    "1:m",
    "many_to_one",
    "m:1",
    "many_to_many",
    "m:m",
]

# -----------------------------
# ID & Reference Generators
# -----------------------------


def generate_uuid() -> UUID:
    """Generate a new UUID4"""
    return uuid4()


def generate_session_id(prefix: str = "SES") -> str:
    """Generate a unique session ID"""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_part = secrets.token_hex(4).upper()
    return f"{prefix}-{timestamp}-{random_part}"


def generate_reference_number(prefix: str = "REF") -> str:
    """Generate a unique reference number"""
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_part = secrets.token_hex(3).upper()
    return f"{prefix}-{timestamp}-{random_part}"


# -----------------------------
# Safe casting
# -----------------------------


def safe_decimal(value: Any, default: Decimal = Decimal("0")) -> Decimal:
    """Safely convert value to Decimal"""
    if value is None:
        return default
    try:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, (int, float)):
            return Decimal(str(value))
        # Strings or other: clean commas
        return Decimal(str(value).replace(",", ""))
    except (ValueError, TypeError, InvalidOperation):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    """Safely convert value to float"""
    if value is None:
        return default

    try:
        # ✅ Handle string
        if isinstance(value, str):
            value = value.strip()
            if value == "":
                return default

        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    """Safely convert value to integer"""
    if value is None:
        return default
    try:
        return int(float(str(value).replace(",", "")))
    except (ValueError, TypeError):
        return default


def safe_str(value: Any, default: str = "") -> str:
    """Safely convert value to string"""
    if value is None:
        return default
    try:
        return str(value).strip()
    except (ValueError, TypeError):
        return default


# -----------------------------
# String normalization
# -----------------------------


def normalize_string(text: str) -> str:
    """Normalize string for comparison (uppercase, collapse spaces, strip punctuation)"""
    if not text:
        return ""
    normalized = re.sub(r"\s+", " ", text.strip().upper())
    normalized = re.sub(r"[^\w\s]", "", normalized)
    return normalized


def normalize_vn_text_no_diacritics(text: str) -> str:
    """
    Normalize Vietnamese text by removing diacritics for looser matching.
    Keeps digits and ASCII letters.
    """
    if not text:
        return ""
    # NFD then filter combining marks
    nfkd = unicodedata.normalize("NFD", text)
    no_diac = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    # Lower, trim extra spaces
    no_diac = re.sub(r"\s+", " ", no_diac).strip()
    return no_diac


def json_encoder(obj):
    """JSON encoder for special types"""
    if isinstance(obj, UUID):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, Enum):
        return obj.value
    # ✅ Handle dataclass in encoder as fallback
    if is_dataclass(obj) and not isinstance(obj, type):
        return dataclass_to_dict(obj)


def dataclass_to_dict(obj: Any) -> Dict[str, Any]:
    """
    Convert dataclass instance to dict with recursive type conversion.

    Handles:
    - UUID -> str
    - Decimal -> float
    - Enum -> value
    - datetime/date -> isoformat
    - Nested dataclasses
    - Lists and dicts with above types
    """
    # Type guard: Ensure it's a dataclass instance, not a class
    if not is_dataclass(obj) or isinstance(obj, type):
        raise TypeError(f"Expected dataclass instance, got {type(obj)}")

    def convert_value(value: Any) -> Any:
        """Recursively convert values to JSON-serializable types"""
        if value is None:
            return None
        elif isinstance(value, UUID):
            return str(value)
        elif isinstance(value, Decimal):
            return float(value)
        elif isinstance(value, Enum):
            return value.value
        elif isinstance(value, (date, datetime)):
            return value.isoformat()
        elif is_dataclass(value) and not isinstance(value, type):
            return dataclass_to_dict(value)
        elif isinstance(value, (list, tuple)):
            return [convert_value(item) for item in value]
        elif isinstance(value, dict):
            return {k: convert_value(v) for k, v in value.items()}
        else:
            return value

    # Convert dataclass to dict then recursively convert values
    result: Dict[str, Any] = {}
    data_dict = asdict(obj)

    for field_name, field_value in data_dict.items():
        result[field_name] = convert_value(field_value)

    return result


def prepare_for_json(obj: Any) -> Any:
    """
    ✅ NEW: Prepare any object for JSON serialization.

    Recursively converts:
    - Dataclass instances -> dict
    - Lists/tuples containing dataclasses
    - Dicts with dataclass values
    - UUID, Decimal, Enum, datetime

    Args:
        obj: Any object (dataclass, list, dict, primitive)

    Returns:
        JSON-serializable version of the object
    """
    if obj is None:
        return None
    elif isinstance(obj, UUID):
        return str(obj)
    elif isinstance(obj, Decimal):
        return float(obj)
    elif isinstance(obj, Enum):
        return obj.value
    elif isinstance(obj, (date, datetime)):
        return obj.isoformat()
    elif is_dataclass(obj) and not isinstance(obj, type):
        # ✅ Dataclass instance -> convert to dict
        return dataclass_to_dict(obj)

    # ✅ Handle SQLAlchemy models safely
    elif hasattr(obj, "__table__"):
        try:
            from sqlalchemy.inspection import inspect as sa_inspect

            mapper = sa_inspect(obj)
            if mapper and hasattr(mapper, "mapper"):
                return {
                    c.key: prepare_for_json(getattr(obj, c.key))
                    for c in mapper.mapper.column_attrs
                }
        except Exception:
            # Fallback to __dict__ if inspection fails
            pass

        # Fallback: use __dict__ and filter SQLAlchemy internals
        if hasattr(obj, "__dict__"):
            return {
                k: prepare_for_json(v)
                for k, v in obj.__dict__.items()
                if not k.startswith("_")
            }

    elif isinstance(obj, (list, tuple)):
        # ✅ List/tuple -> recursively convert items
        return [prepare_for_json(item) for item in obj]
    elif isinstance(obj, dict):
        # ✅ Dict -> recursively convert values
        return {k: prepare_for_json(v) for k, v in obj.items()}
    else:
        # Primitive types (str, int, float, bool)
        return obj


def json_dumps_pretty(
    obj: Any, indent: int = 4, ensure_ascii: bool = False, **kwargs
) -> str:
    """
    Pretty JSON dumps with automatic dataclass and type conversion.

    Handles:
    - Single dataclass instance
    - List of dataclasses
    - Dict with dataclass values
    - Nested structures

    Usage:
        # Single dataclass
        json_str = json_dumps_pretty(my_dataclass)

        # List of dataclasses
        json_str = json_dumps_pretty([dataclass1, dataclass2])

        # Dict with dataclasses
        json_str = json_dumps_pretty({"result": dataclass1})

        # Normal dict/list
        json_str = json_dumps_pretty({"key": "value"})
    """
    # ✅ Prepare object for serialization (handles all cases)
    obj = prepare_for_json(obj)

    return json.dumps(
        obj,
        indent=indent,
        ensure_ascii=ensure_ascii,
        default=json_encoder,  # Fallback encoder
        **kwargs,
    )


def json_dumps_compact(obj: Any, ensure_ascii: bool = False, **kwargs) -> str:
    """
    Compact JSON dumps without indentation.

    Handles dataclasses, lists, dicts automatically.
    """
    obj = prepare_for_json(obj)

    return json.dumps(
        obj,
        ensure_ascii=ensure_ascii,
        default=json_encoder,
        separators=(",", ":"),
        **kwargs,
    )


# -----------------------------
# Numeric strings & formatting
# -----------------------------


def clean_numeric_string(value: Any) -> str:
    """Clean numeric string by removing non-numeric characters except decimal point and minus sign"""
    if value is None:
        return "0"
    value = str(value).strip()
    if value == "":
        return "0"
    cleaned = re.sub(r"[^\d\.\-]", "", value)
    parts = cleaned.split(".")
    if len(parts) > 2:
        cleaned = parts[0] + "." + "".join(parts[1:])
    return cleaned if cleaned else "0"


def format_currency(
    amount: Union[Decimal, float, int, str],
    currency_code: str = "USD",
    decimal_places: int = 2,
) -> str:
    """Format amount as currency string"""
    try:
        decimal_amount = safe_decimal(amount)
        formatted_amount = f"{decimal_amount:.{decimal_places}f}"
        return f"{formatted_amount} {currency_code}"
    except Exception:
        return f"0.00 {currency_code}"


def format_file_size(size_bytes: int) -> str:
    """Format file size in human-readable format"""
    if not isinstance(size_bytes, int) or size_bytes < 0:
        return "0B"
    if size_bytes == 0:
        return "0B"
    size_names = ["B", "KB", "MB", "GB", "TB", "PB"]
    i = min(int(math.floor(math.log(size_bytes, 1024))), len(size_names) - 1)
    p = math.pow(1024, i)
    s = round(size_bytes / p, 2)
    # Avoid trailing .0
    s_str = f"{s:.2f}".rstrip("0").rstrip(".")
    return f"{s_str}{size_names[i]}"


# -----------------------------
# Tax code utilities
# -----------------------------


def clean_tax_code(tax_code: str) -> str:
    """
    Clean and standardize tax code for comparison.

    This function handles Vietnam tax codes by:
    - Removing spaces, hyphens, and other non-numeric characters
    - Ensuring proper format (10 digits or 10-XXX format)
    - Handling empty/null values gracefully

    Args:
        tax_code: Raw tax code string from invoice or database

    Returns:
        Cleaned tax code string, empty if invalid
    """
    if not tax_code or not isinstance(tax_code, str):
        return ""

    # Remove all non-digit characters
    digits_only = re.sub(r"[^\d]", "", tax_code.strip())

    if not digits_only:
        return ""

    # Handle different formats
    if len(digits_only) == 10:
        # Standard 10-digit format
        return digits_only
    elif len(digits_only) == 13:
        # 13-digit format (10 main + 3 branch code)
        return f"{digits_only[:10]}-{digits_only[10:]}"
    elif len(digits_only) < 10:
        # Pad with leading zeros if too short (common OCR issue)
        return digits_only.zfill(10)
    else:
        # Too long or invalid format - return as-is for manual review
        return digits_only


def validate_vn_tax_code(tax_code: str) -> bool:
    """
    Validate Vietnam tax code format.

    Valid formats:
    - 10 digits: main tax code
    - 13 digits (10-XXX): main code with branch suffix

    Args:
        tax_code: Tax code to validate

    Returns:
        True if valid format, False otherwise
    """
    if not tax_code:
        return False

    cleaned = clean_tax_code(tax_code)
    if not cleaned:
        return False

    # Check if it's 10 digits or 10-XXX format
    if len(cleaned) == 10 and cleaned.isdigit():
        return True
    elif (
        len(cleaned) == 14
        and cleaned[10] == "-"
        and cleaned[:10].isdigit()
        and cleaned[11:].isdigit()
    ):
        return True

    return False


# -----------------------------
# Math helpers
# -----------------------------


def calculate_percentage(
    part: Union[Decimal, float, int, str], total: Union[Decimal, float, int, str]
) -> Decimal:
    """Calculate percentage with safe division and round to 2 decimals"""
    try:
        decimal_part = safe_decimal(part)
        decimal_total = safe_decimal(total)
        if decimal_total == 0:
            return Decimal("0")
        percentage = (decimal_part / decimal_total) * 100
        return percentage.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0")


def safe_divide(
    numerator: Union[Decimal, float, int, str],
    denominator: Union[Decimal, float, int, str],
    default: Decimal = Decimal("0"),
) -> Decimal:
    """Safely divide two numbers"""
    try:
        num = safe_decimal(numerator)
        den = safe_decimal(denominator)
        if den == 0:
            return default
        return num / den
    except Exception:
        return default


def round_to_precision(
    value: Union[Decimal, float, int, str], precision: int = 2
) -> Decimal:
    """Round value to specified decimal places"""
    decimal_value = safe_decimal(value)
    quantize_string = "0." + "0" * precision if precision > 0 else "1"
    return decimal_value.quantize(Decimal(quantize_string), rounding=ROUND_HALF_UP)


def compare_amounts(a: Any, b: Any, epsilon: Decimal = Decimal("0.01")) -> bool:
    """
    Compare two amounts within an absolute epsilon (default = 0.01).
    Useful for totals that may differ by a cent due to rounding.
    """
    da, db = safe_decimal(a), safe_decimal(b)
    return abs(da - db) <= epsilon


def normalize_decimal(
    value: Any, default: Decimal = Decimal("0"), precision: int = 2
) -> Decimal:
    """
    Normalize a value to Decimal with optional precision rounding.
    This function extends safe_decimal with additional normalization features.

    Args:
        value: Value to convert to Decimal
        default: Default value if conversion fails
        precision: Number of decimal places to round to (if >= 0)

    Returns:
        Normalized Decimal value
    """
    if value is None:
        return default

    try:
        # Handle existing Decimal
        if isinstance(value, Decimal):
            decimal_value = value
        elif isinstance(value, (int, float)):
            decimal_value = Decimal(str(value))
        else:
            # Handle strings and other types
            str_value = str(value).strip()
            if not str_value:
                return default

            # Clean the string - remove commas, extra spaces
            cleaned = re.sub(r"[,\s]", "", str_value)

            # Handle parentheses as negative (accounting format)
            if cleaned.startswith("(") and cleaned.endswith(")"):
                cleaned = "-" + cleaned[1:-1]

            # Remove any non-numeric characters except decimal point and minus
            cleaned = re.sub(r"[^\d\.\-]", "", cleaned)

            if not cleaned or cleaned in ["-", ".", "-."]:
                return default

            decimal_value = Decimal(cleaned)

        # Apply precision rounding if specified
        if precision >= 0:
            quantize_string = "0." + "0" * precision if precision > 0 else "1"
            decimal_value = decimal_value.quantize(
                Decimal(quantize_string), rounding=ROUND_HALF_UP
            )

        return decimal_value

    except (ValueError, TypeError, InvalidOperation, ArithmeticError):
        return default


# -----------------------------
# Tolerances
# -----------------------------


def calculate_tolerance_range(
    amount: Union[Decimal, float, int, str],
    percentage_tolerance: Optional[Union[Decimal, float, int, str]] = None,
    absolute_tolerance: Optional[Union[Decimal, float, int, str]] = None,
) -> Tuple[Decimal, Decimal]:
    """Calculate tolerance range for amount matching"""
    decimal_amount = safe_decimal(amount)
    min_amount = decimal_amount
    max_amount = decimal_amount

    if percentage_tolerance is not None:
        pct_tolerance = safe_decimal(percentage_tolerance)
        if pct_tolerance > 0:
            tolerance_amount = decimal_amount * (pct_tolerance / Decimal("100"))
            min_amount -= tolerance_amount
            max_amount += tolerance_amount

    if absolute_tolerance is not None:
        abs_tolerance = safe_decimal(absolute_tolerance)
        if abs_tolerance > 0:
            abs_min = decimal_amount - abs_tolerance
            abs_max = decimal_amount + abs_tolerance
            min_amount = min(min_amount, abs_min)
            max_amount = max(max_amount, abs_max)

    return min_amount, max_amount


def is_amount_within_tolerance(
    amount1: Union[Decimal, float, int, str],
    amount2: Union[Decimal, float, int, str],
    percentage_tolerance: Optional[Union[Decimal, float, int, str]] = None,
    absolute_tolerance: Optional[Union[Decimal, float, int, str]] = None,
) -> bool:
    """Check if two amounts are within tolerance"""
    decimal_amount1 = safe_decimal(amount1)
    decimal_amount2 = safe_decimal(amount2)

    if decimal_amount1 == decimal_amount2:
        return True

    min_range, max_range = calculate_tolerance_range(
        decimal_amount1, percentage_tolerance, absolute_tolerance
    )
    return min_range <= decimal_amount2 <= max_range


# -----------------------------
# Fuzzy matching
# -----------------------------


def fuzzy_string_match(str1: str, str2: str, threshold: int = 80) -> Tuple[bool, int]:
    """Perform fuzzy string matching"""
    if not str1 or not str2:
        return False, 0
    normalized_str1 = normalize_string(str1)
    normalized_str2 = normalize_string(str2)
    if normalized_str1 == normalized_str2:
        return True, 100
    ratio = int(fuzz.ratio(normalized_str1, normalized_str2))  # Convert float to int
    return ratio >= threshold, ratio


def find_best_string_match(
    target: str, choices: List[str], threshold: int = 80
) -> Optional[Tuple[str, int]]:
    """Find the best matching string from a list of choices"""
    if not target or not choices:
        return None
    normalized_target = normalize_string(target)
    normalized_choices = [(choice, normalize_string(choice)) for choice in choices]
    best_match: Optional[str] = None
    best_score = 0
    for original, normalized in normalized_choices:
        if normalized_target == normalized:
            return original, 100
        score = int(fuzz.ratio(normalized_target, normalized))  # Convert float to int
        if score >= threshold and score > best_score:
            best_match = original
            best_score = score
    return (best_match, best_score) if best_match else None


def sequence_similarity(a: str, b: str) -> float:
    """Quick similarity score using difflib.SequenceMatcher (0..1)"""
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


# -----------------------------
# Extractors
# -----------------------------


# def extract_numbers_from_string(text: str) -> List[str]:
#     """Extract all numbers from a string (including decimals)"""
#     if not text:
#         return []
#     pattern = r"\d+\.?\d*"
#     numbers = re.findall(pattern, text)
#     return [num for num in numbers if num]


# def extract_po_number_patterns(text: str) -> List[str]:
#     """Extract potential PO number patterns from text"""
#     if not text:
#         return []
#     patterns: List[str] = []
#     t_upper = text.upper()
#     matches1 = re.findall(r"PO[:\s]*(\d{6,12})", t_upper)
#     patterns.extend(matches1)
#     matches2 = re.findall(r"PURCHASE\s+ORDER[:\s]*(\d{6,12})", t_upper)
#     patterns.extend(matches2)
#     matches3 = re.findall(r"\b(\d{6,12})\b", text)
#     patterns.extend(matches3)
#     return list({p for p in patterns})


# def extract_invoice_number_patterns(text: str) -> List[str]:
#     """Extract potential invoice number patterns from text"""
#     if not text:
#         return []
#     patterns: List[str] = []
#     t_upper = text.upper()
#     matches1 = re.findall(r"INV[:\s]*([A-Z0-9\-\_\/\.]{3,20})", t_upper)
#     patterns.extend(matches1)
#     matches2 = re.findall(r"INVOICE[:\s]*([A-Z0-9\-\_\/\.]{3,20})", t_upper)
#     patterns.extend(matches2)
#     matches3 = re.findall(r"BILL[:\s]*([A-Z0-9\-\_\/\.]{3,20})", t_upper)
#     patterns.extend(matches3)
#     return list({p for p in patterns})


# Vietnam Tax Code (Mã số thuế) patterns: 10 digits or 10-XXX
_VN_TAX_CODE_RE = re.compile(r"\b(\d{10})(?:-?(\d{3}))?\b")


def extract_vn_tax_codes(text: str) -> List[str]:
    """Extract Vietnam tax codes (10 or 13-digit with branch suffix)"""
    if not text:
        return []
    results = []
    for m in _VN_TAX_CODE_RE.finditer(text):
        code10 = m.group(1)
        suffix = m.group(2)
        results.append(code10 + (f"-{suffix}" if suffix else ""))
    return list({r for r in results})


def normalize_vn_tax_code(code: str) -> str:
    """Normalize VN tax code (remove spaces, ensure hyphen for 13-digit form)"""
    if not code:
        return ""
    s = re.sub(r"[^\d]", "", code)
    if len(s) == 10:
        return s
    if len(s) == 13:
        return f"{s[:10]}-{s[10:]}"
    return code.strip()


# -----------------------------
# Dates
# -----------------------------

_DATE_PATTERNS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%Y/%m/%d",
    "%d.%m.%Y",
    "%Y.%m.%d",
    "%d %b %Y",
    "%d %B %Y",
)


def try_parse_date(text: Any) -> Optional[date]:
    """
    Try to parse various common date formats to a `date`.
    Accepts datetime/date/str; returns None if not parsable.
    """
    if text is None:
        return None
    if isinstance(text, date) and not isinstance(text, datetime):
        return text
    if isinstance(text, datetime):
        return text.date()
    s = str(text).strip()
    if not s:
        return None
    # Normalize common OCR variants
    s = s.replace("–", "-").replace("—", "-")
    for fmt in _DATE_PATTERNS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    # ISO-like datetime
    try:
        return datetime.fromisoformat(s).date()
    except Exception:
        return None


def try_parse_datetime(text: Any) -> Optional[datetime]:
    """Try to parse various formats to `datetime`"""
    if text is None:
        return None
    if isinstance(text, datetime):
        return text
    if isinstance(text, date):
        return datetime.combine(text, datetime.min.time())
    s = str(text).strip()
    if not s:
        return None
    s = s.replace("–", "-").replace("—", "-")
    # Try ISO first
    try:
        return datetime.fromisoformat(s)
    except Exception:
        pass
    # Try known date-only formats
    d = try_parse_date(s)
    if d:
        return datetime.combine(d, datetime.min.time())
    return None


def calculate_business_days_between(start_date: date, end_date: date) -> int:
    """Calculate business days between two dates (Mon-Fri)"""
    if start_date > end_date:
        return 0
    total_days = (end_date - start_date).days
    weeks = total_days // 7
    remaining_days = total_days % 7
    weekend_days = 0
    current_date = start_date + timedelta(days=weeks * 7)
    for i in range(remaining_days):
        if (current_date + timedelta(days=i)).weekday() >= 5:
            weekend_days += 1
    business_days = weeks * 5 + (remaining_days - weekend_days)
    return max(0, business_days)


def is_working_day(check_date: date) -> bool:
    """Check if a date is a working day (Monday-Friday)"""
    return check_date.weekday() < 5


def get_next_working_day(start_date: date, days_to_add: int = 1) -> date:
    """Get the next working day after adding specified business days"""
    current_date = start_date
    days_added = 0
    while days_added < days_to_add:
        current_date += timedelta(days=1)
        if is_working_day(current_date):
            days_added += 1
    return current_date


# -----------------------------
# Hashing & masking
# -----------------------------


def hash_string(text: str, algorithm: str = "sha256") -> str:
    """Generate hash of a string"""
    if not text:
        return ""
    text_bytes = text.encode("utf-8")
    alg = algorithm.lower()
    if alg == "md5":
        return hashlib.md5(text_bytes).hexdigest()
    if alg == "sha1":
        return hashlib.sha1(text_bytes).hexdigest()
    if alg == "sha256":
        return hashlib.sha256(text_bytes).hexdigest()
    raise ValueError(f"Unsupported hash algorithm: {algorithm}")


def create_data_fingerprint(data: Dict[str, Any]) -> str:
    """Create a fingerprint hash for data integrity checking"""
    sorted_data = json.dumps(data, sort_keys=True, default=str)
    return hash_string(sorted_data)


def mask_sensitive_data(text: str, mask_char: str = "*") -> str:
    """Mask sensitive information in text (emails, 6+ digit numbers)"""
    if not text:
        return text

    def _mask_email(m: re.Match) -> str:
        s = m.group()
        if len(s) <= 6:
            return mask_char * len(s)
        return s[:3] + mask_char * (len(s) - 6) + s[-3:]

    def _mask_digits(m: re.Match) -> str:
        s = m.group()
        if len(s) <= 4:
            return mask_char * len(s)
        return s[:2] + mask_char * (len(s) - 4) + s[-2:]

    text = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        _mask_email,
        text,
    )
    text = re.sub(r"\b\d{6,}\b", _mask_digits, text)
    return text


# -----------------------------
# List utilities
# -----------------------------


def chunk_list(lst: List[Any], chunk_size: int) -> List[List[Any]]:
    """Split a list into chunks of specified size"""
    if chunk_size <= 0:
        return [lst]
    return [lst[i : i + chunk_size] for i in range(0, len(lst), chunk_size)]


def flatten_list(nested_list: Iterable[Iterable[Any]]) -> List[Any]:
    """Flatten a nested iterable of iterables into a list"""
    out: List[Any] = []
    for sub in nested_list:
        out.extend(list(sub))
    return out


def deduplicate_list(
    lst: List[Any], key_func: Optional[Callable[[Any], Any]] = None
) -> List[Any]:
    """Remove duplicates from list while preserving order"""
    seen = set()
    result: List[Any] = []
    for item in lst:
        key = key_func(item) if key_func else item
        if key not in seen:
            seen.add(key)
            result.append(item)
    return result


# -----------------------------
# DataFrame utilities
# -----------------------------


def ensure_columns(df: pd.DataFrame, columns: Dict[str, Any]) -> pd.DataFrame:
    """
    Ensure DataFrame has required columns. If a column is missing, create with default value.
    `columns`: mapping of column_name -> default_value
    """
    for col, default in columns.items():
        if col not in df.columns:
            df[col] = default
    return df


def safe_merge(
    left: pd.DataFrame,
    right: pd.DataFrame,
    on: Union[str, List[str]],
    how: MergeHow = "left",
    suffixes: Tuple[str, str] = ("_x", "_y"),
    validate: Optional[ValidationOptions] = None,
) -> pd.DataFrame:
    """
    Wrapper around pd.merge with safer defaults and optional validation.
    """
    return pd.merge(left, right, on=on, how=how, suffixes=suffixes, validate=validate)


def df_find_best_match(
    df: pd.DataFrame,
    target: str,
    column: str,
    threshold: int = 85,
) -> Optional[Tuple[Any, int]]:
    """
    Find best fuzzy match for `target` in df[column], returning (row_key, score)
    where row_key is the DataFrame index. Returns None if no match >= threshold.
    """
    if column not in df.columns or df.empty or not target:
        return None
    best_idx = None
    best_score = 0
    t_norm = normalize_string(target)
    for idx, val in df[column].items():
        v_norm = normalize_string(safe_str(val))
        if v_norm == t_norm:
            return idx, 100
        score = int(fuzz.ratio(t_norm, v_norm))  # Convert float to int
        if score >= threshold and score > best_score:
            best_score = score
            best_idx = idx
    return (best_idx, best_score) if best_idx is not None else None


# -----------------------------
# Misc
# -----------------------------


def slugify(text: str, max_len: int = 80) -> str:
    """
    Create a filesystem/url-friendly slug (ASCII, lowercase, hyphen-separated).
    """
    if not text:
        return ""
    text = normalize_vn_text_no_diacritics(text)
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text).strip("-")
    return text[:max_len]


def sanitize_filename(name: str, replacement: str = "_") -> str:
    """Remove/replace illegal filename characters across OSes."""
    if not name:
        return ""
    illegal = r'[<>:"/\\|?*\x00-\x1F]'
    name = re.sub(illegal, replacement, name)
    name = re.sub(r"\s+", " ", name).strip()
    # Avoid names like "." or ".."
    if name in {".", ".."}:
        name = f"file{name.count('.')}"
    return name


def ensure_positive_decimal(value: Any, default: Decimal = Decimal("0")) -> Decimal:
    """Convert to Decimal and ensure non-negative"""
    d = safe_decimal(value, default=default)
    return d if d >= 0 else default


def clamp(
    value: Union[int, float, Decimal],
    low: Union[int, float, Decimal],
    high: Union[int, float, Decimal],
):
    """Clamp numeric value to [low, high]"""
    if low > high:
        low, high = high, low
    d = safe_decimal(value)
    return max(Decimal(str(low)), min(d, Decimal(str(high))))


def get_value(obj: Any, key: str) -> Any:
    """Support both dict and object attribute access."""
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


# -----------------------------
# Module exports
# -----------------------------

__all__ = [
    # IDs
    "generate_uuid",
    "generate_session_id",
    "generate_reference_number",
    # Casting
    "safe_decimal",
    "safe_float",
    "safe_int",
    "safe_str",
    # Strings
    "normalize_string",
    "normalize_vn_text_no_diacritics",
    "clean_numeric_string",
    "slugify",
    "sanitize_filename",
    # Numbers & money
    "format_currency",
    "format_file_size",
    "calculate_percentage",
    "safe_divide",
    "round_to_precision",
    "compare_amounts",
    "clamp",
    "ensure_positive_decimal",
    "normalize_decimal",
    # Tolerance
    "calculate_tolerance_range",
    "is_amount_within_tolerance",
    # Fuzzy
    "fuzzy_string_match",
    "find_best_string_match",
    "sequence_similarity",
    # Extractors
    # "extract_numbers_from_string",
    # "extract_po_number_patterns",
    # "extract_invoice_number_patterns",
    "extract_vn_tax_codes",
    "normalize_vn_tax_code",
    # Dates
    "try_parse_date",
    "try_parse_datetime",
    "calculate_business_days_between",
    "is_working_day",
    "get_next_working_day",
    # Hash & mask
    "hash_string",
    "create_data_fingerprint",
    "mask_sensitive_data",
    # Lists
    "chunk_list",
    "flatten_list",
    "deduplicate_list",
    # DataFrame utils
    "ensure_columns",
    "safe_merge",
    "df_find_best_match",
    "get_value",
]
