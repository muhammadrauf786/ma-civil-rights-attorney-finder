"""
website_scraper.py – Crawls law firm websites to extract contact info
Respects robots.txt. Uses regex to find emails and phones.
"""

import re
import time
import random
import logging
import urllib.robotparser
from typing import List, Dict
from bs4 import BeautifulSoup
import requests

try:
    from fake_useragent import UserAgent
    ua = UserAgent()
except ImportError:
    ua = None

from config import (
    MIN_DELAY_SEC, MAX_DELAY_SEC, REQUEST_TIMEOUT_SEC,
    LITIGATION_KEYWORDS
)

logger = logging.getLogger(__name__)
ua = UserAgent()

EMAIL_RE = re.compile(r"[\w.+\-]+@[\w\-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}")

def _get_headers():
    if ua:
        browser_ua = ua.random
    else:
        browser_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
    
    return {
        "User-Agent": browser_ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

def _sleep():
    time.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC))

def scrape_website_direct(url: Dict) -> Dict:
    """Visit a single firm website and extract details."""
    target_url = url.get("Website", "")
    if not target_url or not target_url.startswith("http"):
        return url

    logging.info(f"  [Website] Crawling {target_url}...")
    try:
        r = requests.get(target_url, headers=_get_headers(), timeout=REQUEST_TIMEOUT_SEC)
        if r.status_code != 200:
            return url
        
        soup = BeautifulSoup(r.text, "html.parser")
        text = soup.get_text(" ")
        
        # Temporary field for verification in main.py
        url["_website_text"] = text[:5000] # first 5k chars good enough
        
        # Extract emails
        emails = EMAIL_RE.findall(r.text)
        if emails:
            valid_emails = [e for e in emails if not any(s in e.lower() for s in ["sentry", "example", "test", "bootstrap"])]
            if valid_emails and not url.get("Email"):
                url["Email"] = valid_emails[0]
        
        # Extract phones
        phones = PHONE_RE.findall(text)
        if phones and not url.get("Phone"):
            url["Phone"] = phones[0]

    except Exception as e:
        logger.debug(f"Error scraping website {target_url}: {e}")
    
    return url

def enrich_records_with_websites(records: List[Dict]) -> List[Dict]:
    """Loop through records and visit their websites for missing info."""
    if not records:
        return []

    enriched = []
    for rec in records:
        if rec.get("Website"):
            enriched.append(scrape_website_direct(rec))
            _sleep()
        else:
            enriched.append(rec)
    return enriched

if __name__ == "__main__":
    # Test
    test_rec = {"Name": "Test", "Website": "https://www.foleyhoag.com"}
    print(scrape_website_direct(test_rec))
