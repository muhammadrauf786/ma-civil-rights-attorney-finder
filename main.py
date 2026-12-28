"""
main.py – Master orchestrator for Custom Attorney Lead Finder
With Safe-Stop (Ctrl+C), Atomic-Saving, and Resume functionality.
"""

import os
import sys
import json
import time
import logging
import argparse
import signal
from typing import List, Dict

# ── Path Fix for ModuleNotFoundError ─────────────────────────────
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from tqdm import tqdm
import io

# Force UTF-8 output on Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ── Project modules ──────────────────────────────────────────────
from config import (
    TARGET_LEADS, CHECKPOINT_FILE, OUTPUT_DIR, CIVIL_RIGHTS_KEYWORDS,
    EXCLUDE_KEYWORDS, CIVIL_RIGHTS_QUERIES
)
from scrapers.avvo_scraper          import scrape_avvo, scrape_justia, scrape_martindale
from scrapers.google_maps_scraper   import scrape_google_maps, scrape_google_search_fallback
from scrapers.website_scraper       import scrape_website_direct
from validators.email_validator     import batch_validate_emails
from validators.phone_validator     import batch_validate_phones
from utils.deduplicator             import deduplicate
from export                         import export_all, export_dashboard

# ── Logging ──────────────────────────────────────────────────────
os.makedirs(OUTPUT_DIR, exist_ok=True)
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s – %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(OUTPUT_DIR, "run.log"), encoding="utf-8"),
    ],
)
logger = logging.getLogger("main")

# ── Global state for Safe Exit ────────────────────────────────────
_RECORDS_CACHE = []
_CURRENT_ARGS = None

def save_checkpoint(records: List[Dict]):
    """Atomic write to prevent corruption during crash/stop."""
    if not records: return
    temp_file = CHECKPOINT_FILE + ".tmp"
    try:
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        if os.path.exists(CHECKPOINT_FILE):
            os.remove(CHECKPOINT_FILE)
        os.rename(temp_file, CHECKPOINT_FILE)
        # Real-time Dashboard Update
        export_dashboard(records)
        logger.info(f"Progress Saved: {len(records)} leads in {CHECKPOINT_FILE}")
    except Exception as e:
        logger.error(f"Failed to save checkpoint: {e}")

def load_checkpoint() -> List[Dict]:
    if os.path.exists(CHECKPOINT_FILE):
        try:
            with open(CHECKPOINT_FILE, encoding="utf-8") as f:
                data = json.load(f)
            logger.info(f"Loaded {len(data)} leads from checkpoint.")
            return data
        except Exception:
            logger.warning("Checkpoint corrupted, starting fresh.")
    return []

def handle_safe_stop(sig, frame):
    print("\n\n[!] Safe Stop (Ctrl+C) detected!")
    if _RECORDS_CACHE:
        print(f"[*] Saving {_RECORDS_CACHE.__len__()} leads and exporting to Excel...")
        save_checkpoint(_RECORDS_CACHE)
        if _CURRENT_ARGS and not _CURRENT_ARGS.dry_run:
            export_all(_RECORDS_CACHE)
    print("[✓] Done. Exiting safely.")
    sys.exit(0)

signal.signal(signal.SIGINT, handle_safe_stop)

def _is_relevant(rec: Dict, check_website_text: str = "") -> bool:
    """Strict Civil Rights Filtering."""
    # Mandatory: Phone number
    if not rec.get("Phone") or len(str(rec.get("Phone")).strip()) < 7:
        return False
        
    # Combine available text
    pa = (rec.get("Practice_Areas") or "").lower()
    name = (rec.get("Name") or "").lower()
    notes = (rec.get("Notes") or "").lower()
    combined = f"{pa} {name} {notes} {check_website_text.lower()}"
    
    # 1. Must contain at least one Civil Rights keyword
    has_target = any(kw in combined for kw in CIVIL_RIGHTS_KEYWORDS)
    if not has_target:
        return False
        
    # 2. Avoid commercial dominated firms
    if any(kw in combined for kw in EXCLUDE_KEYWORDS):
        if not ("civil rights" in combined or "discrimination" in combined):
            return False
            
    return True

def run_pipeline(args) -> List[Dict]:
    global _RECORDS_CACHE, _CURRENT_ARGS
    _CURRENT_ARGS = args
    
    all_records = []
    if args.resume:
        all_records = load_checkpoint()
    
    _RECORDS_CACHE = all_records
    target = args.limit or 50000
    location = args.location
    
    import config
    if location and location not in ("Boston, MA", "Massachusetts", "Boston"):
        config.GOOGLE_MAPS_QUERIES = [f"Civil Rights Lawyer in {location}", f"Discrimination Attorney {location}"]
    
    print(f"\n[STAGE 1] Discovery: Processing {len(config.GOOGLE_MAPS_QUERIES)} queries for {location}...\n")

    def sync_and_save(new_list: List[Dict]):
        global _RECORDS_CACHE
        filtered_new = [r for r in new_list if _is_relevant(r)]
        combined = deduplicate(all_records + filtered_new)
        all_records.clear()
        all_records.extend(combined)
        save_checkpoint(all_records)
        _RECORDS_CACHE = all_records
        
        # Real-time Terminal Print
        emails = sum(1 for r in all_records if r.get("Email"))
        print(f"  [+] Status: {len(all_records)} Leads Saved | {emails} with Email")
        print(f"  [>] Dashboard: {os.path.join(OUTPUT_DIR, 'dashboard.html')}")

    # 1. Discovery (Maps)
    if len(all_records) < target and not args.skip_maps:
        logger.info(f"[Maps] Discovery started (Target: {target} total results)...")
        try:
            res = scrape_google_maps(limit=target)
            sync_and_save(res)
        except Exception as e:
            logger.error(f"Discovery Maps failed: {e}")

    # 2. Discovery (Public Directories)
    if len(all_records) < target:
        logger.info(f"[Directory] Official MA Civil Rights profiles...")
        res = scrape_justia(limit=min(target, 5000))
        sync_and_save(res)

    # ── Filtering ────────────────────────────────────────────────
    # We only enrich leads that have a phone and pass the keyword check
    all_records = [r for r in all_records if _is_relevant(r)]
    all_records = deduplicate(all_records)
    save_checkpoint(all_records)
    print(f"\n  Discovery Results: {len(all_records)} valid candidates found.\n")

    # ── Enrichment Stage (Website Verification & Email Extraction) 
    print(f"\n[STAGE 2] One-by-one verification and email extraction for {len(all_records)} leads...")
    
    final_leads = []
    count = 0
    for rec in tqdm(all_records, desc="Enriching Leads", unit="lead"):
        website = rec.get("Website", "")
        # Preserve email if already found
        if rec.get("Email") and _is_relevant(rec):
            final_leads.append(rec)
            continue

        if website and website.startswith("http"):
            updated_rec = scrape_website_direct(rec)
            site_text = updated_rec.pop("_website_text", "")
            if _is_relevant(updated_rec, check_website_text=site_text):
                final_leads.append(updated_rec)
        else:
            rec.pop("_website_text", None)
            if _is_relevant(rec):
                final_leads.append(rec)
        
        count += 1
        if count % 5 == 0:
            save_checkpoint(final_leads)
            _RECORDS_CACHE = final_leads
            print(f"  [+] Milestone: {len(final_leads)} verified leads saved to dashboard.")
            
    all_records = final_leads

    if len(all_records) > target:
        all_records = all_records[:target]

    return all_records

def main():
    parser = argparse.ArgumentParser(description="Civil Rights Lead Finder")
    parser.add_argument("--limit",      type=int, default=10000)
    parser.add_argument("--location",   type=str, default="Massachusetts")
    parser.add_argument("--skip-maps",  action="store_true")
    parser.add_argument("--skip-smtp",  action="store_true")
    parser.add_argument("--resume",     action="store_true")
    parser.add_argument("--dry-run",    action="store_true")
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  ⚖️  CUSTOM CIVIL RIGHTS LEAD FINDER (MA STATE-WIDE)")
    print("=" * 60)
    
    # Check if running in GitHub Actions (non-interactive)
    if os.environ.get("GITHUB_ACTIONS"):
        print("\n[!] Running in GitHub Actions (Non-Interactive Mode)")
        choice = "4" # Select Automation mode automatically
    else:
        print("\n[MENU] Choose what you want to do:")
        print(" 1. 🚀 Start Fresh (Clear old data and begin)")
        print(" 2. 🔄 Resume (Pick up where you left off)")
        print(" 3. 📊 Generate XLSX (Export current data to Excel now)")
        print(" 4. ⚙️  Automation (Use command-line arguments)")
        
        choice = input("\nEnter your choice (1-4): ").strip()
    
    if choice == "1":
        if os.path.exists(CHECKPOINT_FILE):
            try:
                os.remove(CHECKPOINT_FILE)
                print("[!] Previous checkpoint deleted. Starting fresh.")
            except Exception as e:
                print(f"[!] Could not delete checkpoint: {e}")
        args.resume = False
    elif choice == "2":
        args.resume = True
    elif choice == "3":
        print("[*] Loading existing leads and exporting...")
        recs = load_checkpoint()
        if recs:
            export_all(recs)
            print("[✓] Export Complete.")
        else:
            print("[!] No data found in checkpoint to export.")
        return
    elif choice == "4":
        pass # use args as-is
    else:
        print("[!] Defaulting to Resume mode...")
        args.resume = True

    print("\n" + "-" * 60)
    print(f"  Target Limit : {args.limit}")
    print(f"  Target Scope : {args.location}")
    print(f"  Total Queries: {len(load_queries())} loaded from queries.txt")
    print("-" * 60 + "\n")
    
    start_time = time.time()
    results = run_pipeline(args)

    if not args.dry_run and results:
        print(f"\n[STAGE 3] Final Exporting {len(results)} verified leads...")
        export_all(results)
        print("[✓] Process complete. Check 'output' folder.")
    
    print(f"\nTotal Time: {(time.time() - start_time)/60:.2f} minutes")

if __name__ == "__main__":
    from config import load_queries
    main()
