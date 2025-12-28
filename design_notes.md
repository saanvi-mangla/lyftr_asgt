# Design Notes

## Static vs JS Fallback

- Strategy: First attempt static scraping with httpx + selectolax. If the page appears to have minimal content (<500 chars) or contains JS framework indicators (react, vue, spa keywords), fall back to Playwright rendering.

## Wait Strategy for JS

- [x] Network idle
- [ ] Fixed sleep
- [x] Wait for selectors
- Details: Uses Playwright's `wait_until="networkidle"` for initial page load, then 2-second waits after interactions to allow content to load dynamically.

## Click & Scroll Strategy

- Click flows implemented: Tab clicking (`[role="tab"]`), load more buttons (text matching "Load more", "Show more", "View more"), and CSS class selectors (`.load-more`, `.show-more`)
- Scroll / pagination approach: Performs 3 scroll-to-bottom actions with 2-second waits, then attempts to click pagination links ("Next", ">", `.next`, `[aria-label="Next page"]`) up to 2 additional pages
- Stop conditions: Maximum 3 scroll actions, maximum 2 additional pages via pagination, 30-second timeout per operation

## Section Grouping & Labels

- How you group DOM into sections: First tries semantic HTML5 elements (header, nav, main, section, article, aside, footer), then falls back to grouping by headings (h1-h3), and finally uses first 5 content-bearing div elements as sections
- How you derive section `type` and `label`: Type determined by semantic tag name or CSS class/ID patterns (hero, pricing, faq, grid, list). Label uses first heading in section, or first 5-7 words of text content, or defaults to titleized type name.

## Noise Filtering & Truncation

- What you filter out: Sections without meaningful text content or structural elements (empty sections are skipped during processing)
- How you truncate `rawHtml` and set `truncated`: Raw HTML limited to 2000 characters with "..." appended if truncated. The `truncated` boolean field accurately reflects whether content was cut off.