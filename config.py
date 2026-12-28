"""
config.py – Targeted Configuration for Civil Rights Attorneys in Massachusetts
"""

import os

# ─────────────────────────────────────────────
# Target geography: Massachusetts State-Wide
# ─────────────────────────────────────────────
TARGET_CITY       = "Massachusetts"
TARGET_STATE      = "MA"

# Major MA Cities for targeted searching
MA_CITIES = [
    "Boston", "Worcester", "Springfield", "Cambridge", "Lowell", 
    "Brockton", "Quincy", "Lynn", "New Bedford", "Fall River",
    "Somerville", "Lawrence", "Newton", "Framingham", "Haverhill"
]
GREATER_BOSTON = MA_CITIES # Backward compatibility

BASE_DIR         = os.path.dirname(os.path.abspath(__file__))

# ─────────────────────────────────────────────
# Targeted Search Keywords (Civil Rights Only)
# ─────────────────────────────────────────────
QUERY_FILE = os.path.join(BASE_DIR, "queries.txt")

def load_queries():
    if os.path.exists(QUERY_FILE):
        with open(QUERY_FILE, "r", encoding="utf-8") as f:
            return [line.strip() for line in f if line.strip()]
    return [
        "civil rights lawyer Massachusetts",
        "police misconduct attorney Boston MA",
        "constitutional law attorney Massachusetts"
    ]

CIVIL_RIGHTS_QUERIES = load_queries()
GOOGLE_MAPS_QUERIES = CIVIL_RIGHTS_QUERIES # Backward compatibility

# ─────────────────────────────────────────────
# Site Search Queries for Directories
# ─────────────────────────────────────────────
AVVO_QUERIES = ["civil-rights", "discrimination", "constitutional-law"]

# ─────────────────────────────────────────────
# Target & limits
# ─────────────────────────────────────────────
TARGET_LEADS        = 2000
CHECKPOINT_EVERY    = 50

# ─────────────────────────────────────────────
# Paths
# ─────────────────────────────────────────────
OUTPUT_DIR       = os.path.join(BASE_DIR, "output")
CHECKPOINT_FILE  = os.path.join(OUTPUT_DIR, "checkpoint.json")
CSV_OUTPUT       = os.path.join(OUTPUT_DIR, "ma_civil_rights_attorneys.csv")
XLSX_OUTPUT      = os.path.join(OUTPUT_DIR, "ma_civil_rights_attorneys.xlsx")

# ─────────────────────────────────────────────
# CSV columns
# ─────────────────────────────────────────────
CSV_COLUMNS = [
    "Name", "Firm", "Email", "Email_Status",
    "Phone", "Website", "Address",
    "Practice_Areas", "Federal_Experience",
    "Rating", "Review_Count", "Source", "Notes"
]

# ─────────────────────────────────────────────
# Filtering: Practice areas that MUST be present on website
# ─────────────────────────────────────────────
CIVIL_RIGHTS_KEYWORDS = [
    "civil rights", "discrimination", "police misconduct", 
    "constitutional", "civil liberties", "harassment", 
    "fair housing", "racial", "gender", "disability", "ADA",
    "first amendment", "equal rights", "wrongful arrest"
]
LITIGATION_KEYWORDS = CIVIL_RIGHTS_KEYWORDS # Backward compatibility

# Broad Litigation keywords to exclude to stay focused
EXCLUDE_KEYWORDS = [
    "commercial litigation", "business law", "corporate law",
    "bankruptcy", "mergers", "acquisitions", "tax law", "real estate law"
]

# ─────────────────────────────────────────────
# Throttling
# ─────────────────────────────────────────────
BATCH_SIZE          = 50
MAX_RETRIES         = 3
MIN_DELAY_SEC       = 1.0
MAX_DELAY_SEC       = 2.5
REQUEST_TIMEOUT_SEC = 20
ENABLE_SMTP_CHECK   = False  # Faster run, SMTP often blocked on home IPs
SMTP_TIMEOUT        = 10
SMTP_FROM_EMAIL     = "verify@example.com"
