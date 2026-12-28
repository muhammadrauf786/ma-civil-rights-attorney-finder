"""
proxy_manager.py – Proxy rotation util (gracefully degrades to direct connection)
No proxies? No problem. The manager simply returns None and the scrapers
fall back to a direct connection with stealth headers + random delays.
"""

import os
import random
import logging
import requests
from typing import Optional
from config import PROXY_FILE

logger = logging.getLogger(__name__)


class ProxyManager:
    def __init__(self):
        self.proxies: list[str] = []
        self.bad_proxies: set[str] = set()
        self._load()

    # ──────────────────────────────────────────────
    def _load(self):
        if not os.path.exists(PROXY_FILE):
            logger.info("proxies.txt not found – running without proxies.")
            return
        with open(PROXY_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    self.proxies.append(line)
        if self.proxies:
            logger.info(f"Loaded {len(self.proxies)} proxies.")
        else:
            logger.info("proxies.txt is empty – running without proxies.")

    # ──────────────────────────────────────────────
    def get(self) -> Optional[dict]:
        """Return a proxy dict for requests, or None for direct connection."""
        available = [p for p in self.proxies if p not in self.bad_proxies]
        if not available:
            return None
        proxy = random.choice(available)
        return {"http": proxy, "https": proxy}

    # ──────────────────────────────────────────────
    def mark_bad(self, proxy_url: str):
        if proxy_url:
            self.bad_proxies.add(proxy_url)
            logger.warning(f"Marked proxy as bad: {proxy_url}")

    # ──────────────────────────────────────────────
    def ping_test(self) -> int:
        """Returns count of working proxies (0 if none configured)."""
        if not self.proxies:
            return 0
        working = 0
        for p in self.proxies[:5]:          # test first 5 only
            try:
                r = requests.get(
                    "https://httpbin.org/ip",
                    proxies={"http": p, "https": p},
                    timeout=5,
                )
                if r.status_code == 200:
                    working += 1
            except Exception:
                self.bad_proxies.add(p)
        return working
