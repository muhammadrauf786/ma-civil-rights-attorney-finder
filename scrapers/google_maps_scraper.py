"""
google_maps_scraper.py – Scrapes attorney listings from Google Maps via Playwright
Falls back to Google Search scraping if Maps fails.
No proxies required: uses stealth mode + random delays.
"""

import re
import time
import random
import json
import logging
import asyncio
from typing import List, Dict
from config import (
    GOOGLE_MAPS_QUERIES, MIN_DELAY_SEC, MAX_DELAY_SEC,
    CHECKPOINT_FILE, GREATER_BOSTON,
)

logger = logging.getLogger(__name__)


def _sleep(extra: float = 0):
    time.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC) + extra)


# ═══════════════════════════════════════════════
# Playwright Google Maps scraper
# ═══════════════════════════════════════════════
def scrape_google_maps(limit: int = 5000) -> List[Dict]:
    """
    Uses Playwright in headless mode to scroll through Google Maps results.
    Returns a list of attorney record dicts.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        logger.error("Playwright not installed. Run: pip install playwright && playwright install chromium")
        return []

    results = []
    seen = set()

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
            ],
        )
        context = browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/121.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        # Hide webdriver fingerprint
        context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            window.chrome = {runtime: {}};
        """)

        page = context.new_page()

        for query in GOOGLE_MAPS_QUERIES:
            # We don't break the query loop easily now, as we want all results
            logger.info(f"[Maps] Query: {query}")
            try:
                encoded = query.replace(" ", "+")
                url = f"https://www.google.com/maps/search/{encoded}/"
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                _sleep(2)

                # Scroll results panel to load more (Increased for 100+ results)
                scrolled = 0
                last_count = 0
                for _ in range(60): # Increased scroll attempts
                    # Focus the scrollable container if possible, or just press End
                    page.keyboard.press("End")
                    _sleep(1.5)
                    cards = page.query_selector_all('[role="article"], .Nv2PK, [jsaction*="mouseover"]')
                    if len(cards) > 0 and len(cards) == last_count:
                        scrolled += 1
                        if scrolled >= 5: # More patience for loading
                            break
                    else:
                        scrolled = 0
                    last_count = len(cards)
                    if last_count >= 150: # Sufficient for "100 minimum"
                        break

                # Parse each card
                cards = page.query_selector_all('[role="article"], .Nv2PK')
                logger.info(f"[Maps] Found {len(cards)} cards for '{query}'")

                for card in cards:
                    rec = _extract_maps_card(page, card)
                    key = (rec.get("Name", "").lower(), rec.get("Phone", ""))
                    if rec.get("Name") and key not in seen:
                        seen.add(key)
                        results.append(rec)
                    
                    if len(results) >= limit:
                        logger.info(f"[Maps] Reached global limit of {limit}")
                        browser.close()
                        return results

            except Exception as e:
                logger.warning(f"[Maps] Error on query '{query}': {e}")
                _sleep(5)

        browser.close()

    logger.info(f"[Maps] Total collected: {len(results)}")
    return results


def _extract_maps_card(page, card) -> Dict:
    rec = {
        "Name": "", "Firm": "", "Email": "", "Phone": "",
        "Website": "", "Address": "",
        "Practice_Areas": "Civil Litigation", "Federal_Experience": "Unknown",
        "Years_Experience": "", "Rating": "", "Review_Count": "",
        "Source": "Google Maps", "Notes": "",
    }
    try:
        # Name
        name_el = card.query_selector(".qBF1Pd, [jstcache] .fontHeadlineSmall, .NrDZNb")
        if name_el:
            rec["Name"] = name_el.inner_text().strip()
            rec["Firm"] = rec["Name"]   # for firms, name = firm

        # Rating
        rating_el = card.query_selector(".MW4etd, .ZkP5Je span")
        if rating_el:
            rec["Rating"] = rating_el.inner_text().strip()

        # Review count
        rev_el = card.query_selector(".UY7F9, .RDApEe")
        if rev_el:
            m = re.search(r"(\d[\d,]*)", rev_el.inner_text())
            if m:
                rec["Review_Count"] = m.group(1).replace(",", "")

        # Type / Category (Very important for relevance)
        type_el = card.query_selector(".W4Efsd span:first-child")
        if type_el:
            type_text = type_el.inner_text().strip()
            # If Google explicitly says "Civil rights attorney", this is a Gold Lead
            if type_text and any(kw in type_text.lower() for kw in ["attorney", "lawyer", "law firm"]):
                 rec["Practice_Areas"] = type_text

        addr_el = card.query_selector(".W4Efsd > span:last-child, .W4Efsd .UsdlK")
        if addr_el:
            rec["Address"] = addr_el.inner_text().strip()

        # Click card to get full details
        try:
            card.click()
            page.wait_for_selector(".rogA2c, .CsEnBe, .LrzXr", timeout=8000)
            _sleep(1)

            # Phone
            phone_el = page.query_selector('[data-item-id*="phone"] .Io6YTe, .UsdlK[href^="tel:"]')
            if phone_el:
                rec["Phone"] = phone_el.inner_text().strip()

            # Website
            web_el = page.query_selector('[data-item-id*="authority"] a, a[data-item-id*="web"]')
            if web_el:
                rec["Website"] = web_el.get_attribute("href") or ""

            # Full address
            full_addr = page.query_selector('[data-item-id*="address"] .Io6YTe')
            if full_addr:
                rec["Address"] = full_addr.inner_text().strip()

            # Go back - use simple click instead of go_back which reloads the whole page
            back_btn = page.query_selector('button[aria-label*="Back"]')
            if back_btn:
                back_btn.click()
            else:
                page.go_back(wait_until="domcontentloaded", timeout=10000)
            _sleep(1)
        except Exception:
            pass

    except Exception as e:
        logger.debug(f"Maps card extract error: {e}")
    return rec


# ═══════════════════════════════════════════════
# Fallback: Google Search (text-based)
# ═══════════════════════════════════════════════
def scrape_google_search_fallback(limit: int = 300) -> List[Dict]:
    """
    Uses requests + BeautifulSoup to scrape Google search result snippets.
    Less data than Maps, but doesn't need Playwright.
    """
    import requests
    from bs4 import BeautifulSoup

    results = []
    seen = set()
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/121.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    })

    queries = [
        "federal civil litigation attorney Boston MA site:avvo.com OR site:justia.com",
        "\"civil litigation\" attorney \"Boston\" \"MA\" contact email phone",
    ]

    for q in queries:
        if len(results) >= limit:
            break
        for start in range(0, 100, 10):
            if len(results) >= limit:
                break
            url = f"https://www.google.com/search?q={requests.utils.quote(q)}&start={start}&num=10"
            try:
                r = session.get(url, timeout=15)
                soup = BeautifulSoup(r.text, "html.parser")
                items = soup.select(".tF2Cxc, .g")
                for item in items:
                    title_el = item.select_one("h3")
                    link_el  = item.select_one("a")
                    snip_el  = item.select_one(".VwiC3b, .lEBKkf")

                    title = title_el.get_text(strip=True) if title_el else ""
                    link  = link_el["href"] if link_el and link_el.get("href") else ""
                    snip  = snip_el.get_text(strip=True) if snip_el else ""

                    if not title or title.lower() in seen:
                        continue
                    seen.add(title.lower())

                    phone = extract_phone(snip) or extract_phone(title)
                    rec = {
                        "Name": title, "Firm": "", "Email": extract_email(snip),
                        "Phone": phone, "Website": link, "Address": "",
                        "LinkedIn": "", "Practice_Areas": "Civil Litigation",
                        "Federal_Experience": "Unknown",
                        "Years_Experience": "", "Rating": "", "Review_Count": "",
                        "Source": "Google Search", "Notes": snip[:120],
                    }
                    results.append(rec)
            except Exception as e:
                logger.warning(f"Google search error: {e}")
            _sleep(3)

    logger.info(f"[Google Search Fallback] Collected {len(results)}")
    return results


def extract_email(text: str) -> str:
    m = re.search(r"[\w.+\-]+@[\w\-]+\.[a-zA-Z]{2,}", text)
    return m.group(0) if m else ""


def extract_phone(text: str) -> str:
    m = re.search(r"\(?\d{3}\)?[\s.\-]?\d{3}[\s.\-]?\d{4}", text)
    return m.group(0) if m else ""


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    recs = scrape_google_maps(limit=10)
    print(f"Maps sample: {len(recs)} records")
    for r in recs[:3]:
        print(r)
