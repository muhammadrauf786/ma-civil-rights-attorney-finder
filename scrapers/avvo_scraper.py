"""
avvo_scraper.py – Scrapes attorney directories using Playwright (headless browser)
and Google dork fallbacks.

Approach:
  1. Google dork search → site:avvo.com, site:justia.com, site:martindale.com
     to collect individual profile URLs (bypasses 403 on listing pages)
  2. Playwright visits each profile page to extract full details
  3. Massachusetts Bar Association public directory via Playwright

This avoids direct scraping of paginated listing pages which are heavily
protected. Profile pages are more accessible.
"""

import re
import time
import random
import logging
import json
from typing import List, Dict, Optional

import requests
from bs4 import BeautifulSoup

from config import (
    MIN_DELAY_SEC, MAX_DELAY_SEC, MAX_RETRIES,
    REQUEST_TIMEOUT_SEC, GREATER_BOSTON, TARGET_STATE,
)

logger = logging.getLogger(__name__)

# ── Common patterns ───────────────────────────────────────────────
EMAIL_RE   = re.compile(r"[\w.+\-]+@[\w\-]+\.[a-zA-Z]{2,}")
PHONE_RE   = re.compile(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}")
YEARS_RE   = re.compile(r"(\d{4})\s*[–\-]\s*(?:present|current)", re.I)

LITIGATION_TERMS = [
    "litigation", "trial", "federal", "civil", "commercial",
    "class action", "securities", "employment", "antitrust",
    "appellate", "dispute", "court",
]


def _sleep(extra: float = 0):
    time.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC) + extra)


def _is_boston(text: str) -> bool:
    if not text:
        return True
    t = text.lower()
    has_state = "ma" in t or "massachusetts" in t
    has_city  = any(c.lower() in t for c in GREATER_BOSTON)
    return has_state or has_city


def _detect_federal(text: str) -> str:
    t = text.lower()
    federal = ["federal", "district court", "u.s. court", "circuit court",
               "securities", "class action", "antitrust"]
    return "Yes" if any(f in t for f in federal) else "Unknown"


def _year_to_experience(year_str: str) -> str:
    """Convert a license year to approximate years of experience."""
    try:
        yr = int(year_str)
        exp = 2026 - yr
        return str(exp) if 0 < exp < 70 else ""
    except Exception:
        return ""


# ═══════════════════════════════════════════════════════════════════
# STRATEGY 1 – Google dork to collect profile URLs
# ═══════════════════════════════════════════════════════════════════

DORK_QUERIES = [
    # Avvo profiles
    'site:avvo.com/attorneys "Boston" "civil litigation"',
    'site:avvo.com/attorneys "Boston" "federal"',
    'site:avvo.com/attorneys "Massachusetts" "litigation"',
    # Justia profiles
    'site:lawyers.justia.com "Boston, MA" "civil litigation"',
    'site:lawyers.justia.com "Boston" "federal court"',
    'site:lawyers.justia.com "Massachusetts" "civil litigation"',
    # Martindale profiles
    'site:martindale.com "Boston" "civil litigation" attorney',
    'site:martindale.com "Massachusetts" "litigation" attorney',
    # FindLaw
    'site:lawyers.findlaw.com "Boston" "civil litigation"',
    'site:lawyers.findlaw.com "Boston" "federal litigation"',
    # Generic lead terms
    '"civil litigation attorney" "Boston, MA" contact email',
    '"federal litigation" attorney "Boston" firm email phone',
    '"litigation partner" "Boston" attorney contact',
    '"trial attorney" "Boston MA" "federal court" contact',
]


def _google_dork_urls(session: requests.Session, query: str, max_pages: int = 5) -> List[str]:
    """Return a list of result URLs from a Google search dork."""
    urls = []
    for start in range(0, max_pages * 10, 10):
        try:
            r = session.get(
                "https://www.google.com/search",
                params={"q": query, "start": start, "num": 10},
                timeout=REQUEST_TIMEOUT_SEC,
            )
            if r.status_code == 429 or "captcha" in r.text.lower():
                logger.warning(f"[Dork] Rate-limited, sleeping 30s")
                time.sleep(30)
                continue
            soup = BeautifulSoup(r.text, "html.parser")
            links = soup.select("a[href]")
            page_urls = []
            for a in links:
                href = a["href"]
                if href.startswith("/url?q="):
                    href = href.split("/url?q=")[1].split("&")[0]
                if any(domain in href for domain in [
                    "avvo.com/attorneys/", "lawyers.justia.com/lawyer/",
                    "martindale.com/", "lawyers.findlaw.com/",
                ]):
                    if href not in urls:
                        page_urls.append(href)
            urls.extend(page_urls)
            if not page_urls:
                break
        except Exception as e:
            logger.debug(f"[Dork] Error: {e}")
        _sleep()
    return urls


# ═══════════════════════════════════════════════════════════════════
# STRATEGY 2 – Playwright profile page scraper
# ═══════════════════════════════════════════════════════════════════

def _scrape_profile_playwright(page, url: str) -> Optional[Dict]:
    """Visit an attorney profile URL with Playwright and extract data."""
    rec = {
        "Name": "", "Firm": "", "Email": "", "Phone": "",
        "Website": url, "Address": "", 
        "Practice_Areas": "", "Federal_Experience": "Unknown",
        "Years_Experience": "", "Rating": "", "Review_Count": "",
        "Source": "", "Notes": "", "Email_Status": "",
    }
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
        _sleep(1)
        html = page.content()
        soup = BeautifulSoup(html, "html.parser")

        # ── AVVO profile ─────────────────────────────────────────
        if "avvo.com" in url:
            rec["Source"] = "Avvo"
            name = soup.select_one("h1.attorney-name, h1[class*='name'], .display-name h1")
            if name:
                rec["Name"] = name.get_text(strip=True)
            firm = soup.select_one(".firm-name, [class*='firm']")
            if firm:
                rec["Firm"] = firm.get_text(strip=True)
            address = soup.select_one(".address, [class*='address'], .attorney-location")
            if address:
                rec["Address"] = address.get_text(strip=True)
            phone = soup.select_one("[class*='phone'], a[href^='tel:']")
            if phone:
                rec["Phone"] = phone.get_text(strip=True).replace("tel:", "")
            rating = soup.select_one(".avvo-rating-number, [class*='rating']")
            if rating:
                rec["Rating"] = rating.get_text(strip=True)
            practices = soup.select(".practice-area-name, [class*='practice'] li")
            if practices:
                rec["Practice_Areas"] = ", ".join(p.get_text(strip=True) for p in practices[:8])
            lic_year = soup.select_one("[class*='licensed'], [class*='admitted']")
            if lic_year:
                m = re.search(r"(\d{4})", lic_year.get_text())
                if m:
                    rec["Years_Experience"] = _year_to_experience(m.group(1))

        # ── JUSTIA profile ───────────────────────────────────────
        elif "justia.com" in url:
            rec["Source"] = "Justia"
            name = soup.select_one("h1.attorney-name, h1[class*='name'], h1.lawyer-name")
            if name:
                rec["Name"] = name.get_text(strip=True)
            firm = soup.select_one(".firm-name, .office-name")
            if firm:
                rec["Firm"] = firm.get_text(strip=True)
            addr = soup.select_one(".address")
            if addr:
                rec["Address"] = addr.get_text(strip=True)
            tel = soup.select_one("a[href^='tel:']")
            if tel:
                rec["Phone"] = tel.get_text(strip=True)
            prac = soup.select(".practice-area-name a, .practice-areas li a")
            if prac:
                rec["Practice_Areas"] = ", ".join(p.get_text(strip=True) for p in prac[:8])
            yrs = soup.select_one("[class*='years'], [class*='licensed']")
            if yrs:
                m = re.search(r"(\d{4})", yrs.get_text())
                if m:
                    rec["Years_Experience"] = _year_to_experience(m.group(1))

        # ── FindLaw profile ──────────────────────────────────────
        elif "findlaw.com" in url:
            rec["Source"] = "FindLaw"
            name = soup.select_one("h1, .attorney-name, [class*='name'] h1")
            if name:
                rec["Name"] = name.get_text(strip=True)
            firm = soup.select_one(".firm-name, [class*='firm']")
            if firm:
                rec["Firm"] = firm.get_text(strip=True)
            tel = soup.select_one("a[href^='tel:']")
            if tel:
                rec["Phone"] = tel.get_text(strip=True)

        # ── Generic fallback ─────────────────────────────────────
        else:
            rec["Source"] = "Directory"
            name = soup.select_one("h1")
            if name:
                rec["Name"] = name.get_text(strip=True)

        # ── Universal: email, LinkedIn from full text ────────────
        text = soup.get_text(" ")
        html_str = str(soup)
        emails = EMAIL_RE.findall(html_str)
        clean = [e for e in emails if not any(s in e for s in ["@sentry","@test","@example"])]
        if clean:
            rec["Email"] = clean[0]
        phones = PHONE_RE.findall(text)
        if phones and not rec["Phone"]:
            rec["Phone"] = phones[0]
        li = re.search(r"https?://(?:www\.)?linkedin\.com/in/[\w\-]+", html_str)
        if li:
            rec["LinkedIn"] = li.group(0)

        rec["Federal_Experience"] = _detect_federal(
            f"{rec['Practice_Areas']} {rec['Notes']}"
        )

    except Exception as e:
        logger.debug(f"Profile scrape error {url}: {e}")

    return rec if rec["Name"] else None


# ═══════════════════════════════════════════════════════════════════
# STRATEGY 3 – Massachusetts Board of Bar Overseers (public search)
# ═══════════════════════════════════════════════════════════════════

def scrape_mass_bar_playwright(limit: int = 400) -> List[Dict]:
    """
    Scrapes the Massachusetts Board of Bar Overseers public attorney search.
    URL: https://www.massbbo.org/AttorneySearch
    No auth required – fully public.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return []

    results = []
    from config import MA_CITIES
    cities = MA_CITIES

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox","--disable-dev-shm-usage"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36",
        )
        page = context.new_page()

        for city in cities:
            if len(results) >= limit:
                break
            try:
                logger.info(f"[MassBar] Searching city: {city}")
                page.goto("https://www.massbbo.org/AttorneySearch", timeout=20000)
                _sleep(1)

                # Fill city field and submit
                city_input = page.query_selector('input[name*="city" i], input[id*="city" i], #City')
                if city_input:
                    city_input.fill(city)
                    page.keyboard.press("Enter")
                    page.wait_for_load_state("networkidle", timeout=10000)
                    _sleep(1)

                html = page.content()
                soup = BeautifulSoup(html, "html.parser")

                # Parse result table rows
                rows = soup.select("tr[class*='row'], table tbody tr, .result-row")
                for row in rows:
                    cells = row.find_all(["td", "th"])
                    if len(cells) < 3:
                        continue
                    texts = [c.get_text(strip=True) for c in cells]
                    # Typical columns: Name | Bar# | Address | Status
                    rec = {
                        "Name": texts[0] if texts else "",
                        "Firm": "",
                        "Email": "",
                        "Phone": "",
                        "Website": "",
                        "Address": texts[2] if len(texts) > 2 else "",
                        "LinkedIn": "",
                        "Practice_Areas": "",
                        "Federal_Experience": "Unknown",
                        "Years_Experience": "",
                        "Rating": "",
                        "Review_Count": "",
                        "Source": "MA Bar",
                        "Notes": f"Status: {texts[-1]}" if texts else "",
                        "Email_Status": "",
                    }
                    if rec["Name"] and _is_boston(rec["Address"]):
                        results.append(rec)

            except Exception as e:
                logger.warning(f"[MassBar] Error for city {city}: {e}")
            _sleep(1)

        browser.close()

    logger.info(f"[MassBar] Collected {len(results)} records")
    return results


# ═══════════════════════════════════════════════════════════════════
# MAIN EXPORTED FUNCTIONS (called by main.py)
# ═══════════════════════════════════════════════════════════════════

def scrape_avvo(limit: int = 600) -> List[Dict]:
    """
    Step 1: Google dork to get Avvo/Justia/FindLaw profile URLs
    Step 2: Playwright visits each profile to extract data
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.error("Playwright not installed.")
        return []

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    })

    # Step 1: collect profile URLs via Google dorks
    logger.info("[Avvo/Justia/FindLaw] Collecting profile URLs via Google dorks...")
    all_urls = []
    seen_urls = set()
    for query in DORK_QUERIES[:8]:   # use first 8 queries for speed
        if len(all_urls) >= limit:
            break
        urls = _google_dork_urls(session, query, max_pages=4)
        for u in urls:
            if u not in seen_urls:
                seen_urls.add(u)
                all_urls.append(u)
        logger.info(f"  [Dork] '{query[:50]}...' → {len(urls)} URLs (total: {len(all_urls)})")

    logger.info(f"[Dork] Total profile URLs to scrape: {len(all_urls)}")
    if not all_urls:
        logger.warning("[Dork] No profile URLs found. Google may be blocking. Falling back to MA Bar.")
        return []

    # Step 2: Playwright scrapes each profile
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--no-sandbox","--disable-dev-shm-usage","--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36",
            locale="en-US",
        )
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.new_page()

        for i, url in enumerate(all_urls[:limit]):
            logger.info(f"[Profile] {i+1}/{min(len(all_urls), limit)}: {url[:70]}")
            rec = _scrape_profile_playwright(page, url)
            if rec and _is_boston(rec.get("Address", "") + rec.get("Notes", "")):
                results.append(rec)
            _sleep()

        browser.close()

    logger.info(f"[Avvo/Justia/FindLaw] Collected {len(results)} records")
    return results


def scrape_justia(limit: int = 400) -> List[Dict]:
    """Alias – runs the MA Bar scraper as a reliable second source."""
    return scrape_mass_bar_playwright(limit=limit)


def scrape_martindale(limit: int = 300) -> List[Dict]:
    """
    Martindale-Hubbell via Google dork + Playwright profile visits.
    Re-uses the same dork pipeline targeting martindale.com.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return []

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36",
    })

    mart_dorks = [
        'site:martindale.com "Boston" "civil litigation" attorney -hub',
        'site:martindale.com "Boston" "federal" attorney lawyer -hub',
        'site:martindale.com "Massachusetts" "litigation" attorney -hub',
    ]

    all_urls = []
    seen_urls = set()
    for query in mart_dorks:
        if len(all_urls) >= limit:
            break
        urls = _google_dork_urls(session, query, max_pages=3)
        for u in urls:
            if u not in seen_urls:
                seen_urls.add(u)
                all_urls.append(u)

    logger.info(f"[Martindale] Profile URLs found: {len(all_urls)}")
    if not all_urls:
        return []

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/121.0 Safari/537.36",
        )
        page = context.new_page()
        for i, url in enumerate(all_urls[:limit]):
            rec = _scrape_profile_playwright(page, url)
            if rec:
                rec["Source"] = "Martindale"
                if _is_boston(rec.get("Address", "")):
                    results.append(rec)
            _sleep()
        browser.close()

    logger.info(f"[Martindale] Collected {len(results)} records")
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    r1 = scrape_avvo(limit=5)
    print(f"Avvo/Dork sample: {len(r1)} records")
    for r in r1[:2]:
        print(r)
