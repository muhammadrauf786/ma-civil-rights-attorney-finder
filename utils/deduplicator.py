"""
deduplicator.py – Merge and deduplicate attorney records
Priority: email match > phone match > fuzzy name+firm match (≥85%)
"""

import re
import logging
from typing import List, Dict
from rapidfuzz import fuzz

logger = logging.getLogger(__name__)


def _norm_email(email: str) -> str:
    return (email or "").strip().lower()


def _norm_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    return digits[-10:] if len(digits) >= 10 else digits


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _merge(base: Dict, new: Dict) -> Dict:
    """Fill empty fields in *base* with values from *new*."""
    for k, v in new.items():
        if v and not base.get(k):
            base[k] = v
    # Merge practice areas (union)
    pa_base = set((base.get("Practice_Areas") or "").split(","))
    pa_new  = set((new.get("Practice_Areas")  or "").split(","))
    merged  = ", ".join(sorted(x.strip() for x in pa_base | pa_new if x.strip()))
    base["Practice_Areas"] = merged
    return base


def deduplicate(records: List[Dict]) -> List[Dict]:
    """
    Deduplicate records list in-place.
    Returns cleaned, merged list.
    """
    seen_email: Dict[str, int] = {}   # norm_email -> index in result
    seen_phone: Dict[str, int] = {}   # norm_phone -> index in result
    result: List[Dict] = []
    dupes = 0

    for rec in records:
        email = _norm_email(rec.get("Email", ""))
        phone = _norm_phone(rec.get("Phone", ""))
        name  = _norm_name(rec.get("Name", ""))
        firm  = _norm_name(rec.get("Firm", ""))

        # ── 1. Email match ──────────────────────────────────
        if email and email in seen_email:
            result[seen_email[email]] = _merge(result[seen_email[email]], rec)
            dupes += 1
            continue

        # ── 2. Phone match ──────────────────────────────────
        if phone and phone in seen_phone:
            result[seen_phone[phone]] = _merge(result[seen_phone[phone]], rec)
            dupes += 1
            continue

        # ── 3. Fuzzy name+firm match ─────────────────────────
        found = False
        for idx, existing in enumerate(result):
            ex_name = _norm_name(existing.get("Name", ""))
            ex_firm = _norm_name(existing.get("Firm", ""))
            name_score = fuzz.token_sort_ratio(name, ex_name)
            firm_score = fuzz.token_sort_ratio(firm, ex_firm)
            if name_score >= 88 and (firm_score >= 80 or not firm or not ex_firm):
                result[idx] = _merge(result[idx], rec)
                dupes += 1
                found = True
                break
        if found:
            continue

        # ── New unique record ────────────────────────────────
        idx = len(result)
        result.append(rec)
        if email:
            seen_email[email] = idx
        if phone:
            seen_phone[phone] = idx

    logger.info(f"Deduplication: {len(records)} → {len(result)} records ({dupes} merged)")
    return result
