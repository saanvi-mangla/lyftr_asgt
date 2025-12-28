from fastapi import FastAPI, Request, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, HttpUrl
import httpx
import asyncio
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse
import json
import re
from typing import List, Dict, Any, Optional
from selectolax.parser import HTMLParser
from playwright.async_api import async_playwright
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()
templates = Jinja2Templates(directory="templates")

class ScrapeRequest(BaseModel):
    url: HttpUrl

class Link(BaseModel):
    text: str
    href: str

class Image(BaseModel):
    src: str
    alt: str

class Content(BaseModel):
    headings: List[str]
    text: str
    links: List[Link]
    images: List[Image]
    lists: List[List[str]]
    tables: List[Any]

class Section(BaseModel):
    id: str
    type: str
    label: str
    sourceUrl: str
    content: Content
    rawHtml: str
    truncated: bool

class Meta(BaseModel):
    title: str
    description: str
    language: str
    canonical: Optional[str]

class Interactions(BaseModel):
    clicks: List[str]
    scrolls: int
    pages: List[str]

class Error(BaseModel):
    message: str
    phase: str

class ScrapeResult(BaseModel):
    url: str
    scrapedAt: str
    meta: Meta
    sections: List[Section]
    interactions: Interactions
    errors: List[Error]

class ScrapeResponse(BaseModel):
    result: ScrapeResult

class WebScraper:
    def __init__(self):
        self.timeout = 30
        self.max_html_length = 2000
        
    def is_js_heavy(self, html: str) -> bool:
        """Heuristic to determine if page needs JS rendering"""
        js_indicators = [
            'react-root', 'ng-app', 'vue-app', 'spa-app',
            'document.createElement', '__NEXT_DATA__', 'window.React'
        ]
        
        # Check for minimal content
        parser = HTMLParser(html)
        main_text = parser.text(strip=True)
        
        # If very little text content AND JS indicators, likely JS-heavy
        if len(main_text) < 200:
            html_lower = html.lower()
            for indicator in js_indicators:
                if indicator in html_lower:
                    return True
            
        # Check for obvious JS framework patterns
        html_lower = html.lower()
        if any(indicator in html_lower for indicator in ['<div id="root">', '<div id="app">', 'loading...']):
            return True
                
        return False
    
    def extract_meta(self, parser: HTMLParser, url: str) -> Meta:
        """Extract meta information from HTML"""
        title_tag = parser.css_first('title')
        title = title_tag.text(strip=True) if title_tag else ""
        
        # Try og:title if no title
        if not title:
            og_title = parser.css_first('meta[property="og:title"]')
            title = og_title.attrs.get('content', '') if og_title else ""
        
        # Description
        desc_tag = parser.css_first('meta[name="description"]')
        description = desc_tag.attrs.get('content', '') if desc_tag else ""
        
        if not description:
            og_desc = parser.css_first('meta[property="og:description"]')
            description = og_desc.attrs.get('content', '') if og_desc else ""
        
        # Language
        html_tag = parser.css_first('html')
        language = html_tag.attrs.get('lang', 'en') if html_tag else 'en'
        
        # Canonical
        canonical_tag = parser.css_first('link[rel="canonical"]')
        canonical = canonical_tag.attrs.get('href') if canonical_tag else None
        if canonical:
            canonical = urljoin(url, canonical)
        
        return Meta(
            title=title,
            description=description,
            language=language,
            canonical=canonical
        )
    
    def make_absolute_url(self, href: str, base_url: str) -> str:
        """Convert relative URL to absolute"""
        return urljoin(base_url, href)
    
    def extract_sections(self, parser: HTMLParser, url: str) -> List[Section]:
        """Extract sections from HTML"""
        sections = []
        section_id = 0
        
        # Find semantic sections
        semantic_selectors = [
            'header', 'nav', 'main', 'section', 'article', 'aside', 'footer'
        ]
        
        found_sections = []
        for selector in semantic_selectors:
            elements = parser.css(selector)
            for elem in elements:
                found_sections.append((elem, selector))
        
        # If no semantic sections, group by headings
        if not found_sections:
            headings = parser.css('h1, h2, h3')
            for heading in headings:
                # Get content until next heading of same or higher level
                section_elem = heading.parent
                if section_elem:
                    found_sections.append((section_elem, 'section'))
        
        # Fallback: create sections from main content areas
        if not found_sections:
            main_content = parser.css('div')
            content_divs = []
            for elem in main_content:
                text = elem.text(strip=True)
                if text and len(text) > 20:  # Only meaningful content
                    content_divs.append(elem)
            
            # Take top 5 content divs
            for elem in content_divs[:5]:
                found_sections.append((elem, 'section'))
        
        # Final fallback: use body content
        if not found_sections:
            body = parser.css_first('body')
            if body and body.text(strip=True):
                found_sections.append((body, 'section'))
        
        for elem, tag_type in found_sections:
            content = self.extract_content(elem, url)
            
            # Skip if no meaningful content
            if not content.text.strip() and not content.headings and not content.links:
                continue
            
            # Determine section type
            section_type = self.determine_section_type(elem, tag_type)
            
            # Generate label
            label = self.generate_label(content, section_type)
            
            # Get raw HTML (truncated)
            raw_html = str(elem)
            truncated = len(raw_html) > self.max_html_length
            if truncated:
                raw_html = raw_html[:self.max_html_length] + "..."
            
            section = Section(
                id=f"{section_type}-{section_id}",
                type=section_type,
                label=label,
                sourceUrl=url,
                content=content,
                rawHtml=raw_html,
                truncated=truncated
            )
            sections.append(section)
            section_id += 1
        
        return sections
    
    def determine_section_type(self, elem, tag_type: str) -> str:
        """Determine section type based on element"""
        if tag_type in ['header']:
            return 'hero'
        elif tag_type in ['nav']:
            return 'nav'
        elif tag_type in ['footer']:
            return 'footer'
        
        # Check for common patterns
        class_attr = elem.attrs.get('class', '').lower()
        id_attr = elem.attrs.get('id', '').lower()
        
        combined = f"{class_attr} {id_attr}"
        
        if any(word in combined for word in ['hero', 'banner', 'jumbotron']):
            return 'hero'
        elif any(word in combined for word in ['price', 'pricing', 'plan']):
            return 'pricing'
        elif any(word in combined for word in ['faq', 'question']):
            return 'faq'
        elif any(word in combined for word in ['grid', 'card']):
            return 'grid'
        elif any(word in combined for word in ['list']):
            return 'list'
        
        return 'section'
    
    def generate_label(self, content: Content, section_type: str) -> str:
        """Generate human-readable label for section"""
        if content.headings:
            return content.headings[0]
        
        if content.text:
            words = content.text.split()[:7]
            return ' '.join(words)
        
        return section_type.title()
    
    def extract_content(self, elem, url: str) -> Content:
        """Extract content from element"""
        # Headings
        headings = []
        for h in elem.css('h1, h2, h3, h4, h5, h6'):
            text = h.text(strip=True)
            if text:
                headings.append(text)
        
        # Text content
        text = elem.text(strip=True)
        
        # Links
        links = []
        for a in elem.css('a[href]'):
            href = a.attrs.get('href')
            link_text = a.text(strip=True)
            if href and link_text:
                absolute_href = self.make_absolute_url(href, url)
                links.append(Link(text=link_text, href=absolute_href))
        
        # Images
        images = []
        for img in elem.css('img[src]'):
            src = img.attrs.get('src')
            alt = img.attrs.get('alt', '')
            if src:
                absolute_src = self.make_absolute_url(src, url)
                images.append(Image(src=absolute_src, alt=alt))
        
        # Lists
        lists = []
        for ul in elem.css('ul, ol'):
            list_items = []
            for li in ul.css('li'):
                item_text = li.text(strip=True)
                if item_text:
                    list_items.append(item_text)
            if list_items:
                lists.append(list_items)
        
        # Tables (simplified)
        tables = []
        for table in elem.css('table'):
            table_data = []
            for row in table.css('tr'):
                row_data = []
                for cell in row.css('td, th'):
                    row_data.append(cell.text(strip=True))
                if row_data:
                    table_data.append(row_data)
            if table_data:
                tables.append(table_data)
        
        return Content(
            headings=headings,
            text=text,
            links=links,
            images=images,
            lists=lists,
            tables=tables
        )
    
    async def static_scrape(self, url: str) -> tuple[HTMLParser, List[Error]]:
        """Perform static HTML scraping"""
        errors = []
        
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(str(url))
                response.raise_for_status()
                
                parser = HTMLParser(response.text)
                return parser, errors
                
        except httpx.TimeoutException:
            errors.append(Error(message=f"Timeout fetching {url}", phase="fetch"))
        except httpx.HTTPStatusError as e:
            errors.append(Error(message=f"HTTP {e.response.status_code}: {e.response.reason_phrase}", phase="fetch"))
        except Exception as e:
            errors.append(Error(message=str(e), phase="fetch"))
        
        return None, errors
    
    async def js_scrape(self, url: str) -> tuple[HTMLParser, Interactions, List[Error]]:
        """Perform JS rendering with Playwright"""
        errors = []
        interactions = Interactions(clicks=[], scrolls=0, pages=[])
        
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                page = await browser.new_page()
                
                # Navigate to page
                await page.goto(str(url), wait_until="networkidle", timeout=self.timeout * 1000)
                interactions.pages.append(str(url))
                
                # Look for clickable elements (tabs, load more buttons)
                click_selectors = [
                    '[role="tab"]',
                    'button:has-text("Load more")',
                    'button:has-text("Show more")',
                    'button:has-text("View more")',
                    '.load-more',
                    '.show-more'
                ]
                
                for selector in click_selectors:
                    try:
                        element = page.locator(selector).first
                        if await element.is_visible():
                            await element.click()
                            interactions.clicks.append(selector)
                            await page.wait_for_timeout(2000)  # Wait for content to load
                    except:
                        pass  # Element not found or not clickable
                
                # Scroll to load more content
                for i in range(3):  # Scroll depth of 3
                    try:
                        await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                        interactions.scrolls += 1
                        await page.wait_for_timeout(2000)  # Wait for content to load
                    except:
                        break
                
                # Check for pagination
                pagination_selectors = [
                    'a:has-text("Next")',
                    'a:has-text(">")',
                    '.next',
                    '[aria-label="Next page"]'
                ]
                
                for i in range(2):  # Visit up to 2 more pages
                    clicked_pagination = False
                    for selector in pagination_selectors:
                        try:
                            element = page.locator(selector).first
                            if await element.is_visible():
                                await element.click()
                                interactions.clicks.append(selector)
                                await page.wait_for_load_state("networkidle")
                                current_url = page.url
                                if current_url not in interactions.pages:
                                    interactions.pages.append(current_url)
                                clicked_pagination = True
                                break
                        except:
                            continue
                    
                    if not clicked_pagination:
                        break
                
                # Get final HTML
                html = await page.content()
                parser = HTMLParser(html)
                
                await browser.close()
                return parser, interactions, errors
                
        except Exception as e:
            errors.append(Error(message=str(e), phase="render"))
        
        return None, interactions, errors
    
    async def scrape(self, url: str) -> ScrapeResult:
        """Main scraping method"""
        errors = []
        interactions = Interactions(clicks=[], scrolls=0, pages=[str(url)])
        
        # Try static scraping first
        parser, static_errors = await self.static_scrape(url)
        errors.extend(static_errors)
        
        # Check if we need JS rendering
        needs_js = False
        if parser is None:
            needs_js = True
        elif self.is_js_heavy(str(parser.html)):
            needs_js = True
        
        # Fall back to JS rendering if needed
        if needs_js:
            parser, interactions, js_errors = await self.js_scrape(url)
            errors.extend(js_errors)
        
        if parser is None:
            # Complete failure - return minimal result
            return ScrapeResult(
                url=str(url),
                scrapedAt=datetime.now(timezone.utc).isoformat(),
                meta=Meta(title="", description="", language="en", canonical=None),
                sections=[],
                interactions=interactions,
                errors=errors
            )
        
        # Extract data
        meta = self.extract_meta(parser, str(url))
        sections = self.extract_sections(parser, str(url))
        
        return ScrapeResult(
            url=str(url),
            scrapedAt=datetime.now(timezone.utc).isoformat(),
            meta=meta,
            sections=sections,
            interactions=interactions,
            errors=errors
        )

scraper = WebScraper()

@app.get("/healthz")
async def health_check():
    return {"status": "ok"}

@app.post("/scrape", response_model=ScrapeResponse)
async def scrape_url(request: ScrapeRequest):
    try:
        # Validate URL scheme
        if request.url.scheme not in ['http', 'https']:
            raise HTTPException(status_code=400, detail="Only http(s) URLs are supported")
        
        result = await scraper.scrape(str(request.url))
        return ScrapeResponse(result=result)
        
    except Exception as e:
        logger.error(f"Scraping error: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)