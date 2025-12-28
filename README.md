# Universal Website Scraper

A full-stack web scraper built with FastAPI and Playwright that can handle both static and JavaScript-rendered content.

## Setup and Running

1. Make the run script executable and run it:
```bash
chmod +x run.sh
./run.sh
```

This will:
- Create/activate a virtual environment
- Install all dependencies including Playwright browsers
- Start the server on http://localhost:8000

## Environment Details

- The `run.sh` script automatically runs `playwright install` to download browser binaries
- Requires Python 3.10+ 
- Uses uvicorn as the ASGI server

## Testing URLs

Three primary URLs used for testing:

1. **https://en.wikipedia.org/wiki/Artificial_intelligence** — Static page with rich content, headers, and semantic sections. Good for testing basic HTML parsing and section detection.

2. **https://vercel.com/** — JS-heavy marketing page with interactive elements, tabs, and dynamic content loading. Tests the fallback to Playwright rendering.

3. **https://news.ycombinator.com/** — Pagination-heavy site with "More" links. Tests pagination depth ≥ 3 and click interactions.

## API Endpoints

- `GET /healthz` - Health check endpoint
- `POST /scrape` - Main scraping endpoint (accepts JSON with `url` field)
- `GET /` - Frontend interface

## Features

- **Dual Mode Scraping**: Attempts static scraping first, falls back to JS rendering when needed
- **Interactive Elements**: Handles tabs, "Load more" buttons, and pagination
- **Deep Crawling**: Supports scroll and pagination to depth ≥ 3
- **Section Detection**: Groups content into semantic sections with proper labeling
- **Noise Filtering**: Filters out common UI noise elements
- **JSON Viewer**: Clean web interface for viewing and downloading results

## Known Limitations

- Some sites may block automation (returns appropriate errors)
- Limited to same-origin crawling for security
- Timeouts set to 30 seconds per operation
- HTML truncation at 2000 characters for rawHtml field