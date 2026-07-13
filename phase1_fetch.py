"""Phase 1: Fetch product pages using Playwright (real browser).

Extracts structured data (JSON-LD), meta tags, and product zone text.
No more keyword-based material extraction — raw data goes to LLM in Phase 3.
"""

import asyncio
import json
import os
import signal
import subprocess
from dataclasses import dataclass
from typing import Optional

from playwright.async_api import async_playwright
from playwright_stealth import Stealth

from config import DOMAIN_SUBS


@dataclass
class SiteData:
    jsonld: Optional[dict] = None          # Structured product data from JSON-LD
    meta_title: Optional[str] = None       # og:title
    meta_description: Optional[str] = None  # og:description or meta description
    product_text: Optional[str] = None     # Cleaned text from product zone (max 4000 chars)
    url_status: str = "ok"                 # ok / blocked / not_found / timeout / no_url / product_removed
    source_url: Optional[str] = None       # Actual source URL (e.g. from You.com search result)

    def get_material(self) -> Optional[str]:
        """Extract material from best available source (JSON-LD only)."""
        if self.jsonld:
            for key in ["material", "composition", "fabric"]:
                if key in self.jsonld:
                    return self.jsonld[key]
        return None

    def get_summary_for_llm(self) -> str:
        """Build text summary for LLM prompt."""
        parts = []
        if self.jsonld:
            parts.append(f"SITE JSON-LD: {json.dumps(self.jsonld, ensure_ascii=False)[:1500]}")
        if self.meta_description:
            parts.append(f"SITE META: {self.meta_description[:500]}")
        if self.product_text:
            parts.append(f"SITE TEXT: {self.product_text[:2500]}")
        if not parts:
            parts.append("SITE: unavailable")
        return "\n".join(parts)


def _fix_url(url: str) -> str:
    """Apply domain substitutions."""
    if not url:
        return url
    for old, new in DOMAIN_SUBS.items():
        if old in url:
            url = url.replace(old, new)
    return url


# ── JavaScript extraction snippets ────────────────────────────────

EXTRACT_JSONLD_JS = """
() => {
    const scripts = document.querySelectorAll('script[type="application/ld+json"]');
    for (const s of scripts) {
        try {
            const data = JSON.parse(s.textContent);
            const items = data['@graph'] || [data];
            for (const item of items) {
                if (item['@type'] === 'Product' || item['@type'] === 'IndividualProduct') {
                    return JSON.stringify(item);
                }
            }
        } catch(e) {}
    }
    return null;
}
"""

EXTRACT_META_JS = """
() => ({
    title: document.querySelector('meta[property="og:title"]')?.content || document.title || "",
    description: document.querySelector('meta[property="og:description"]')?.content
                 || document.querySelector('meta[name="description"]')?.content || "",
})
"""

EXTRACT_PRODUCT_TEXT_JS = """
() => {
    // Close popups
    document.querySelectorAll('[class*=modal],[class*=popup],[class*=overlay],[class*=cookie],[class*=consent]')
        .forEach(e => e.remove());

    // Click composition/details tabs
    const tabTexts = ['Composition', 'Состав', 'Material', 'Details', 'Description',
                      'Подробнее', 'Composición', 'Descripción', 'Dettagli'];
    for (const text of tabTexts) {
        const el = [...document.querySelectorAll('button, a, [role=tab], summary')]
            .find(e => e.textContent.trim().toLowerCase().includes(text.toLowerCase()));
        if (el) { try { el.click(); } catch(e) {} }
    }

    // Remove noise
    document.querySelectorAll('nav, header, footer, [class*=recommend], [class*=similar], [class*=recently], [class*=newsletter], [class*=banner]')
        .forEach(e => e.remove());

    // Get product zone text
    const main = document.querySelector('[class*=product-detail], [class*=productDetail], [class*=pdp], main, [role=main], article');
    const text = (main || document.body).innerText;
    return text.substring(0, 4000);
}
"""

_REMOVED_PHRASES = [
    "no longer available", "is no longer available",
    "ya no está disponible", "product not found",
    "page not found", "this product is unavailable",
    "out of stock permanently", "permanently out of stock",
    "товар не найден", "снят с продажи", "товар удалён",
    "this item is no longer available",
    "prodotto non disponibile", "non disponibile",
    "produkt nicht verfügbar", "nicht mehr verfügbar",
    "article n'est plus disponible",
]

# JavaScript: dismiss cookie/country popups by clicking matching buttons
DISMISS_POPUPS_JS = """
() => {
    const dismissTexts = [
        'accept', 'aceptar', 'accept all', 'accept cookies', 'accetta',
        'continue', 'yes, continue', 'continuar',
        'agree', 'got it', 'ok', 'close',
        'i agree', 'j\\'accepte', 'akzeptieren',
        'yes, continue on spain', 'yes, continue on',
    ];
    const buttons = [...document.querySelectorAll('button, a[role=button], [class*=cookie] button, [class*=consent] button, [class*=modal] button, [class*=popup] button, [class*=dialog] button')];
    let clicked = 0;
    for (const btn of buttons) {
        const text = btn.textContent.trim().toLowerCase();
        if (dismissTexts.some(d => text.includes(d))) {
            try { btn.click(); clicked++; } catch(e) {}
        }
    }
    return clicked;
}
"""

# JavaScript: check if page has product-like content (price, product name, add-to-cart)
CHECK_PRODUCT_CONTENT_JS = """
() => {
    // Check for price indicators
    const hasPrice = !!document.querySelector('[class*=price], [data-testid*=price], [itemprop=price], .product-price');
    // Check for add-to-cart button
    const hasCart = !!document.querySelector('[class*=add-to-cart], [class*=addToCart], [class*=add-to-bag], [data-testid*=cart], button[name*=add]');
    // Check for product structured data
    const hasJsonLd = [...document.querySelectorAll('script[type="application/ld+json"]')].some(s => {
        try { const d = JSON.parse(s.textContent); return d['@type'] === 'Product' || (d['@graph'] && d['@graph'].some(i => i['@type'] === 'Product')); } catch(e) { return false; }
    });
    // Check for og:type product
    const ogType = document.querySelector('meta[property="og:type"]')?.content || '';
    const hasOgProduct = ogType.includes('product');
    // Check body text length (real product pages have substantial content)
    const bodyLen = (document.body?.innerText || '').length;
    return { hasPrice, hasCart, hasJsonLd, hasOgProduct, bodyLen };
}
"""


# ── Browser lifecycle helpers ─────────────────────────────────────

CONCURRENT_PAGES = 5
CONTEXT_RECYCLE_EVERY = 50
PAGE_NAV_TIMEOUT = 15000

_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

BROWSER_ARGS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-crash-reporter",
    "--disable-extensions",
    "--disable-background-networking",
    "--disable-default-apps",
    "--disable-sync",
    "--no-first-run",
    "--disable-setuid-sandbox",
    "--disable-blink-features=AutomationControlled",
]


def _get_browser_pid(browser) -> Optional[int]:
    try:
        if hasattr(browser, "_impl_obj") and hasattr(browser._impl_obj, "_browser_process"):
            return browser._impl_obj._browser_process.pid
    except Exception:
        pass
    return None


def _force_kill_pid(pid: Optional[int]) -> None:
    if not pid:
        return
    try:
        os.kill(pid, signal.SIGKILL)
        print(f"  [browser] Force-killed PID={pid}")
    except (OSError, ProcessLookupError):
        pass


def _cleanup_zombie_chromium() -> None:
    """Kill leftover Chromium processes from previous runs. Safe to call before launch."""
    try:
        result = subprocess.run(
            ["pgrep", "-f", "chromium|chrome-linux"],
            capture_output=True, text=True, timeout=3,
        )
        pids = [s.strip() for s in result.stdout.strip().split("\n") if s.strip()]
        killed = 0
        for pid_str in pids:
            try:
                os.kill(int(pid_str), signal.SIGKILL)
                killed += 1
            except (OSError, ValueError):
                pass
        if killed > 0:
            print(f"  [browser] Cleaned up {killed} zombie Chromium process(es)")
    except Exception:
        pass


# ── Single URL fetch (page lifecycle owned here) ──────────────────

async def _fetch_single_url(
    i: int,
    url: str,
    context,
    results: list,
    debug: bool = False,
) -> None:
    """Fetch one URL. Creates and closes its own page. Writes result into results[i]."""
    page = None
    try:
        page = await context.new_page()

        # ── Existing parsing logic (unchanged) ────────────────────
        response = await page.goto(url, wait_until="domcontentloaded", timeout=PAGE_NAV_TIMEOUT)
        http_status = response.status if response else 0

        # Fixed wait for SPA rendering (networkidle hangs on analytics-heavy sites)
        await page.wait_for_timeout(3000)

        # Dismiss cookie/country popups
        try:
            dismissed = await page.evaluate(DISMISS_POPUPS_JS)
            if dismissed:
                await page.wait_for_timeout(2500)  # wait for content behind popup
        except Exception:
            pass

        # Debug logging for first 5 pages
        if debug:
            url_after = page.url
            title = await page.title()
            print(f"  [DEBUG] Row {i}: http_status={http_status}, redirected_to={url_after[:100]}, title={title[:60]}")

        # Content-based status check
        content_check = await page.evaluate(CHECK_PRODUCT_CONTENT_JS)
        has_product = (
            content_check.get("hasPrice")
            or content_check.get("hasCart")
            or content_check.get("hasJsonLd")
            or content_check.get("hasOgProduct")
            or content_check.get("bodyLen", 0) > 2000
        )

        if debug:
            print(f"  [DEBUG] Row {i}: content_check={content_check}, has_product={has_product}")

        # If HTTP 4xx+ AND no product content → truly not found
        if http_status >= 400 and not has_product:
            results[i] = SiteData(url_status="not_found")
            return

        # Extract JSON-LD
        jsonld_str = await page.evaluate(EXTRACT_JSONLD_JS)
        jsonld = json.loads(jsonld_str) if jsonld_str else None

        # Extract meta
        meta = await page.evaluate(EXTRACT_META_JS)

        # Extract product text (clicks tabs, removes noise)
        product_text = await page.evaluate(EXTRACT_PRODUCT_TEXT_JS)

        # Check if product was removed
        if product_text and any(phrase in product_text.lower() for phrase in _REMOVED_PHRASES):
            results[i] = SiteData(
                url_status="product_removed",
                meta_title=meta.get("title"),
                product_text=product_text[:500],
            )
            return

        # Final fallback: if no product signals at all and page is tiny
        if not has_product and not jsonld and (not product_text or len(product_text) < 200):
            results[i] = SiteData(url_status="not_found")
            return

        results[i] = SiteData(
            jsonld=jsonld,
            meta_title=meta.get("title"),
            meta_description=meta.get("description"),
            product_text=product_text,
            url_status="ok",
        )
        # ── End existing parsing logic ────────────────────────────

    except Exception as e:
        if debug:
            print(f"  [DEBUG] Row {i}: exception={type(e).__name__}: {str(e)[:120]}")
        err_str = str(e).lower()
        if "timeout" in err_str:
            results[i] = SiteData(url_status="timeout")
        elif "target page, context or browser has been closed" in err_str or "target closed" in err_str or "targetclosed" in err_str:
            results[i] = SiteData(url_status="browser_error")
        else:
            results[i] = SiteData(url_status="blocked")
    finally:
        if page:
            try:
                await page.close()
            except Exception:
                pass


# ── Batch fetch ───────────────────────────────────────────────────

async def _fetch_all_async(urls: list[str], cancel_check=None) -> list[SiteData]:
    """Fetch all product URLs with Playwright. One browser, recycled contexts."""
    results: list[Optional[SiteData]] = [None] * len(urls)

    # Pre-mark rows without URLs
    work_indices = []  # indices into urls[] that need fetching
    for i, url in enumerate(urls):
        url_str = str(url or "").strip()
        if not url_str or url_str == "nan" or not url_str.startswith("http"):
            results[i] = SiteData(url_status="no_url")
        else:
            results[i] = None  # to be filled
            work_indices.append(i)

    if not work_indices:
        return results

    total_work = len(work_indices)
    debug_set = set(work_indices[:5])  # debug first 5

    # Kill zombies from previous runs before starting
    _cleanup_zombie_chromium()

    stealth = Stealth()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=BROWSER_ARGS)
        browser_pid = _get_browser_pid(browser)
        print(f"  [browser] Launched PID={browser_pid}")

        context = await browser.new_context(user_agent=_USER_AGENT)
        await stealth.apply_stealth_async(context)
        context_url_count = 0

        cancelled = False
        try:
            for batch_start in range(0, total_work, CONCURRENT_PAGES):
                if cancel_check:
                    try:
                        cancel_check()
                    except Exception:
                        cancelled = True
                        break

                batch_idx_slice = work_indices[batch_start: batch_start + CONCURRENT_PAGES]

                # Log what we're fetching
                for idx in batch_idx_slice:
                    url_str = str(urls[idx] or "")
                    seq = batch_start + batch_idx_slice.index(idx) + 1
                    print(f"  Fetching {seq}/{total_work}: {url_str[:80]}...")

                # Run batch in parallel — each task manages its own page
                tasks = [
                    asyncio.wait_for(
                        _fetch_single_url(
                            idx,
                            _fix_url(str(urls[idx]).strip()),
                            context,
                            results,
                            debug=(idx in debug_set),
                        ),
                        timeout=25,
                    )
                    for idx in batch_idx_slice
                ]
                batch_results = await asyncio.gather(*tasks, return_exceptions=True)

                for k, idx in enumerate(batch_idx_slice):
                    seq = batch_start + k + 1
                    if isinstance(batch_results[k], asyncio.TimeoutError):
                        print(f"  Done {seq}/{total_work}: status=timeout (hard 25s)")
                        results[idx] = SiteData(url_status="timeout")
                    elif isinstance(batch_results[k], Exception):
                        print(f"  Done {seq}/{total_work}: status=error ({batch_results[k]})")
                        results[idx] = SiteData(url_status="error")
                    else:
                        status = results[idx].url_status if results[idx] else "error"
                        print(f"  Done {seq}/{total_work}: status={status}")

                context_url_count += len(batch_idx_slice)

                # Recycle CONTEXT (not browser) every CONTEXT_RECYCLE_EVERY URLs
                if context_url_count >= CONTEXT_RECYCLE_EVERY and batch_start + CONCURRENT_PAGES < total_work:
                    print(f"  [browser] Recycling context after {context_url_count} URLs...")
                    try:
                        await context.close()
                    except Exception:
                        pass

                    try:
                        context = await browser.new_context(user_agent=_USER_AGENT)
                        await stealth.apply_stealth_async(context)
                    except Exception as e:
                        # Browser died — only now do we restart it
                        print(f"  [browser] Browser died ({e}), restarting...")
                        _force_kill_pid(browser_pid)
                        await asyncio.sleep(2)
                        browser = await p.chromium.launch(headless=True, args=BROWSER_ARGS)
                        browser_pid = _get_browser_pid(browser)
                        print(f"  [browser] New PID={browser_pid}")
                        context = await browser.new_context(user_agent=_USER_AGENT)
                        await stealth.apply_stealth_async(context)

                    context_url_count = 0

        finally:
            try:
                await context.close()
            except Exception:
                pass
            try:
                await browser.close()
            except Exception:
                pass
            _force_kill_pid(browser_pid)
            # Final zombie cleanup
            _cleanup_zombie_chromium()

    # Safety: fill any remaining None
    for i in range(len(results)):
        if results[i] is None:
            results[i] = SiteData(url_status="error")

    # Re-raise cancellation after browser is closed
    if cancelled and cancel_check:
        cancel_check()

    return results


def run_phase1(urls: list[str], cancel_check=None) -> list[SiteData]:
    """Synchronous wrapper for Phase 1."""
    print(f"Phase 1: Fetching {len(urls)} product URLs (Playwright)...")
    results = asyncio.run(_fetch_all_async(urls, cancel_check=cancel_check))
    ok = sum(1 for r in results if r.url_status == "ok")
    jsonld_count = sum(1 for r in results if r.jsonld)
    print(f"Phase 1 done: {ok}/{len(urls)} fetched, {jsonld_count} with JSON-LD")
    return results
