# ma-civil-rights-attorney-finder: Attorney Leads, Honest Limits

A Python pipeline that searches Google Maps with 144 Massachusetts civil rights queries, adds Massachusetts bar directory records, visits firm websites for contact details, deduplicates, and exports CSV, XLSX and an HTML dashboard.

Write-up with honest limits: https://muhammadrauf.com/ma-civil-rights-attorney-finder-massachusetts/

## Honest scope

- Credit: organised discovery, filtering, enrichment, checkpoint and export stages, Ctrl+C safe stop, dashboard refresh on save, 144 unique Massachusetts civil rights queries, and a deduplicator that merges by email, then phone, then fuzzy name with practice-area union.
- The running pipeline uses Google Maps and the Massachusetts bar directory only. The function named scrape_justia is an alias for the bar directory scraper. Avvo, Martindale, LinkedIn and Google search fallback code exists but is never called.
- Email and phone validators exist but are never called by the pipeline. Email_Status stays empty, phones are never normalised or area-code checked, and the skip-smtp flag changes nothing.
- The relevance filter requires a phone value of at least seven characters and one keyword. Broad words like gender, racial and harassment admit unrelated records, while the capitalised ADA keyword never matches lowercased text, so disability practices can be dropped.
- Website enrichment takes the first email and first phone regex match on one page. The scraper header claims robots.txt respect, but no robots check runs. The proxy manager is never used.
- Saving an empty record list leaves the old checkpoint and dashboard in place, so stale data can look current. Dashboard fields are interpolated without HTML escaping.
- The Sunday GitHub Actions workflow commits the output folder, including collected contact data, back to this public repository. Review that before enabling automation. Keep collected data private and check each source terms before automated collection.

## Installation

```bash
git clone https://github.com/muhammadrauf786/ma-civil-rights-attorney-finder.git
cd ma-civil-rights-attorney-finder
pip install -r requirements.txt
playwright install chromium
python main.py --limit 1000 --skip-smtp
```

The program opens an interactive menu unless it detects GitHub Actions. The requirements file pins an old asyncio backport that modern Python does not need.

## Testing

Checked 28 December 2026. Every Python file, the query list, proxy notes, landing page and workflow were read as committed. All Python files pass syntax checks. There is no test suite. No live Maps, directory or firm website scraping was performed and no real attorney data was touched. Relevance behaviour was checked with invented records and the rest is static trace.

## Build order

1. Wire the email and phone validators into the pipeline, or label output unverified.
2. Fix the relevance filter keyword casing and broad single words, with invented-record tests.
3. Prefer attorney-specific contacts, parse mailto first, crawl contact pages, record provenance.
4. Honour robots.txt, identify the crawler honestly, document source permissions.
5. Escape dashboard fields, stamp run date and counts, clear or banner stale output.
6. Make checkpoint replacement a single atomic rename.
7. Stop committing collected contact data publicly. Keep output private and alert on empty runs.
8. Remove the asyncio backport pin and unused dependencies, add tests.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE).
