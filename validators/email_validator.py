"""
email_validator.py – 3-stage email validation: syntax → MX → SMTP
"""

import re
import socket
import smtplib
import logging
import dns.resolver
from typing import Tuple
from config import SMTP_TIMEOUT, SMTP_FROM_EMAIL, ENABLE_SMTP_CHECK

logger = logging.getLogger(__name__)

EMAIL_RE = re.compile(
    r"^[\w.+\-]{1,64}@[a-zA-Z0-9\-]{1,255}\.[a-zA-Z]{2,}$"
)

DISPOSABLE_DOMAINS = {
    "mailinator.com", "guerrillamail.com", "trashmail.com",
    "10minutemail.com", "tempmail.com", "yopmail.com",
}


def validate_email(email: str) -> Tuple[bool, str]:
    """
    Returns (is_valid: bool, status: str)
    Status: 'valid' | 'invalid_syntax' | 'disposable' | 'no_mx' | 'smtp_fail' | 'unverifiable'
    """
    if not email or not isinstance(email, str):
        return False, "empty"

    email = email.strip().lower()

    # ── Stage 1: Syntax ──────────────────────────────────────────
    if not EMAIL_RE.match(email):
        return False, "invalid_syntax"

    domain = email.split("@")[1]

    if domain in DISPOSABLE_DOMAINS:
        return False, "disposable"

    # ── Stage 2: MX Record ───────────────────────────────────────
    try:
        mx_records = dns.resolver.resolve(domain, "MX")
        mx_host = str(sorted(mx_records, key=lambda r: r.preference)[0].exchange).rstrip(".")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.exception.DNSException):
        return False, "no_mx"
    except Exception as e:
        logger.debug(f"MX lookup failed for {domain}: {e}")
        return True, "unverifiable"   # domain exists, MX check inconclusive

    # ── Stage 3: SMTP RCPT TO ────────────────────────────────────
    if not ENABLE_SMTP_CHECK:
        return True, "valid_syntax_mx"

    try:
        with smtplib.SMTP(timeout=SMTP_TIMEOUT) as smtp:
            smtp.connect(mx_host, 25)
            smtp.helo("verify.example.com")
            smtp.mail(SMTP_FROM_EMAIL)
            code, _ = smtp.rcpt(email)
            if code == 250:
                return True, "valid"
            elif code in (550, 551, 553):
                return False, "smtp_fail"
            else:
                return True, "unverifiable"
    except (smtplib.SMTPConnectError, socket.error, OSError):
        # Port 25 blocked or timeout → fall back to MX-only result
        return True, "unverifiable"
    except Exception as e:
        logger.debug(f"SMTP check error for {email}: {e}")
        return True, "unverifiable"


def batch_validate_emails(records: list) -> list:
    """Add Email_Status field to each record."""
    for rec in records:
        email = rec.get("Email", "")
        if email:
            is_valid, status = validate_email(email)
            rec["Email_Status"] = status
            if not is_valid and status not in ("unverifiable", "valid_syntax_mx"):
                rec["Email"] = ""
                rec["Email_Status"] = status
        else:
            rec["Email_Status"] = "missing"
    return records
