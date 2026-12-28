"""
linkedin_scraper.py – Collects public LinkedIn profile URLs via Google dorks
No login required. Uses Google search result pages only.
"""

import re
import time
import random
import logging
import requests
from typing import List, Dict
from bs4 import BeautifulSoup
from config import MIN_DELAY_SEC, MAX_DELAY_SEC, REQUEST_TIMEOUT_SEC

logger = logging.getLogger(__name__)

LINKEDIN_PROFILE_RE = re.compile(r"https?://(?:www\.)?linkedin\.com/in/([\w\-]+)")

QUERIES = [
    'site:linkedin.com/in "federal litigation" "Boston"',
    'site:linkedin.com/in "civil litigation attorney" "Boston, MA"',
    'site:linkedin.com/in "litigation partner" "Boston" attorney',
    'site:linkedin.com/in "trial attorney" "Boston, Massachusetts"',
    'site:linkedin.com/in "commercial litigation" "Boston" lawyer',
]


def _sleep():
    time.sleep(random.uniform(MIN_DELAY_SEC, MAX_DELAY_SEC))


def _make_session():
    s = requests.Session()
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/121.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Referer": "https://www.google.com/",
    })
    return s


def _parse_google_results(soup: BeautifulSoup) -> List[Dict]:
    records = []
    items = soup.select(".tF2Cxc, .g, [data-sokoban-container]")

    for item in items:
        link_el  = item.select_one("a")
        title_el = item.select_one("h3")
        snip_el  = item.select_one(".VwiC3b, .lEBKkf, .IsZvec")

        link  = link_el["href"] if link_el and link_el.get("href") else ""
        title = title_el.get_text(strip=True) if title_el else ""
        snip  = snip_el.get_text(strip=True) if snip_el else ""

        if "linkedin.com/in/" not in link:
            continue

        m = LINKEDIN_PROFILE_RE.search(link)
        profile_id = m.group(1) if m else ""

        # Parse name from title: "First Last - Title | LinkedIn"
        name = title.split(" - ")[0].split(" | ")[0].strip() if title else ""
        headline = title.split(" - ")[1].strip() if " - " in title else snip[:100]

        records.append({
            "Name": name,
            "Firm": _extract_firm_from_headline(headline),
            "Email": "",
            "Phone": "",
            "Website": "",
            "Address": "Boston, MA",
            "LinkedIn": f"https://www.linkedin.com/in/{profile_id}",
            "Practice_Areas": _extract_practice_from_headline(headline),
            "Federal_Experience": _detect_federal_headline(headline),
            "Years_Experience": "",
            "Rating": "",
            "Review_Count": "",
            "Source": "LinkedIn (Google)",
            "Notes": headline[:120],
            "Email_Status": "",
        })

    return records


def _extract_firm_from_headline(text: str) -> str:
    """Try to extract firm name from LinkedIn headline."""
    # Common patterns: "Partner at Foley Hoag | Litigation"
    m = re.search(r"at (.+?)(?:\||$)", text)
    if m:
        return m.group(1).strip().title()
    m = re.search(r"[@·] (.+?)(?:\||·|$)", text)
    if m:
        return m.group(1).strip()
    return ""


def _extract_practice_from_headline(text: str) -> str:
    found = []
    for kw in ["litigation", "federal", "civil", "commercial", "employment",
               "securities", "class action", "trial", "antitrust"]:
        if kw in text.lower():
            found.append(kw.title())
    return ", ".join(found) if found else "Civil Litigation"


def _detect_federal_headline(text: str) -> str:
    federal_terms = ["federal", "district court", "u.s. court", "circuit"]
    return "Yes" if any(t in text.lower() for t in federal_terms) else "Unknown"


def scrape_linkedin(limit: int = 400) -> List[Dict]:
    session = _make_session()
    results = []
    seen_profiles = set()

    for query in QUERIES:
        if len(results) >= limit:
            break
        for start in range(0, 80, 10):
            if len(results) >= limit:
                break
            url = (
                f"https://www.google.com/search"
                f"?q={requests.utils.quote(query)}&start={start}&num=10"
            )
            logger.info(f"[LinkedIn] Google dork: {query[:60]}... page {start//10+1}")
            try:
                r = session.get(url, timeout=REQUEST_TIMEOUT_SEC)
                if r.status_code == 429 or "captcha" in r.text.lower():
                    logger.warning("[LinkedIn] Rate-limited by Google, sleeping 15s")
                    time.sleep(15)
                    continue
                soup = BeautifulSoup(r.text, "html.parser")
                recs = _parse_google_results(soup)
                for rec in recs:
                    pid = rec["LinkedIn"]
                    if pid and pid not in seen_profiles:
                        seen_profiles.add(pid)
                        results.append(rec)
            except Exception as e:
                logger.warning(f"[LinkedIn] Error: {e}")
            _sleep()

    logger.info(f"[LinkedIn] Collected {len(results)} profiles")
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    recs = scrape_linkedin(limit=10)
    print(f"LinkedIn sample: {len(recs)} records")
    for r in recs[:3]:
        print(r)
