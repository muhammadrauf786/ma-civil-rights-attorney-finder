"""
phone_validator.py – Normalize and validate US phone numbers
Filters to Massachusetts area codes associated with Boston.
"""

import re
import logging
import phonenumbers
from phonenumbers import geocoder, carrier
from typing import Tuple

logger = logging.getLogger(__name__)

# Massachusetts area codes
MA_AREA_CODES = {
    "617", "857",  # Boston / Cambridge core
    "781", "339",  # Greater Boston suburbs
    "508", "774",  # South/Southwest MA
    "978", "351",  # North Shore / Greater Lowell
    "413",         # Western MA (less common but valid)
}

# Fallback raw regex
RAW_PHONE_RE = re.compile(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}")


def normalize_phone(raw: str) -> str:
    """
    Normalize a raw phone string to (XXX) XXX-XXXX format.
    Returns empty string if not a valid US number.
    """
    if not raw:
        return ""
    # Strip extensions
    raw = re.sub(r"(?i)\s*(ext|x)\.?\s*\d+", "", raw).strip()
    try:
        parsed = phonenumbers.parse(raw, "US")
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
    except Exception:
        pass
    # Manual fallback: extract 10 digits
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return ""


def is_boston_phone(phone: str) -> bool:
    """Return True if phone area code is associated with Massachusetts."""
    if not phone:
        return True   # unknown – don't filter out
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) >= 3:
        area = digits[:3]
        return area in MA_AREA_CODES
    return True


def validate_phone(raw: str) -> Tuple[str, bool]:
    """
    Returns (normalized_phone, is_valid).
    is_valid = True if it looks like a real US/Boston-area number.
    """
    normalized = normalize_phone(raw)
    if not normalized:
        return "", False
    valid = is_boston_phone(normalized)
    return normalized, valid


def batch_validate_phones(records: list) -> list:
    """Normalize and validate Phone field in all records."""
    for rec in records:
        raw = rec.get("Phone", "")
        normed, valid = validate_phone(raw)
        rec["Phone"] = normed if valid else ""
    return records
