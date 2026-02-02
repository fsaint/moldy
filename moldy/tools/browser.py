"""Browser tool - web browsing using Playwright."""

import asyncio
import logging
from typing import Any
from urllib.parse import urlparse

from moldy.tools.base import BaseTool

logger = logging.getLogger("moldy.tools.browser")

# Rate limiting configuration
RATE_LIMIT_REQUESTS = 10
RATE_LIMIT_WINDOW = 60  # seconds


class BrowserTool(BaseTool):
    """Web browsing tool using Playwright."""

    def __init__(self):
        self._browser = None
        self._context = None
        self._request_times: list[float] = []

    @property
    def name(self) -> str:
        return "browser"

    @property
    def description(self) -> str:
        return """Navigate to web pages and extract information.
Can fetch page content, get page title, take screenshots, and extract text.
Use this tool to browse the web and gather information from websites."""

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["navigate", "get_content", "get_title", "screenshot", "click", "type"],
                    "description": "The browser action to perform",
                },
                "url": {
                    "type": "string",
                    "description": "URL to navigate to (required for 'navigate' action)",
                },
                "selector": {
                    "type": "string",
                    "description": "CSS selector for click/type actions",
                },
                "text": {
                    "type": "string",
                    "description": "Text to type (for 'type' action)",
                },
            },
            "required": ["action"],
        }

    async def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Execute a browser action."""
        action = kwargs.get("action")

        # Check rate limit
        if not self._check_rate_limit():
            return {"error": "Rate limit exceeded. Please wait before making more requests."}

        try:
            if action == "navigate":
                return await self._navigate(kwargs.get("url"))
            elif action == "get_content":
                return await self._get_content()
            elif action == "get_title":
                return await self._get_title()
            elif action == "screenshot":
                return await self._screenshot()
            elif action == "click":
                return await self._click(kwargs.get("selector"))
            elif action == "type":
                return await self._type(kwargs.get("selector"), kwargs.get("text"))
            else:
                return {"error": f"Unknown action: {action}"}

        except Exception as e:
            logger.error(f"Browser error: {e}")
            return {"error": str(e)}

    def _check_rate_limit(self) -> bool:
        """Check if rate limit allows the request."""
        import time

        current_time = time.time()
        # Remove old timestamps
        self._request_times = [
            t for t in self._request_times
            if current_time - t < RATE_LIMIT_WINDOW
        ]

        if len(self._request_times) >= RATE_LIMIT_REQUESTS:
            return False

        self._request_times.append(current_time)
        return True

    async def _ensure_browser(self):
        """Ensure browser is initialized."""
        if self._browser is None:
            from playwright.async_api import async_playwright

            playwright = await async_playwright().start()
            self._browser = await playwright.chromium.launch(
                headless=True,
                args=[
                    "--disable-gpu",
                    "--disable-dev-shm-usage",
                    "--disable-setuid-sandbox",
                    "--no-sandbox",
                ],
            )
            self._context = await self._browser.new_context(
                user_agent="Mozilla/5.0 (Moldy Agent) AppleWebKit/537.36",
                viewport={"width": 1280, "height": 720},
            )

    async def _get_page(self):
        """Get or create a page."""
        await self._ensure_browser()
        pages = self._context.pages
        if pages:
            return pages[0]
        return await self._context.new_page()

    async def _navigate(self, url: str | None) -> dict[str, Any]:
        """Navigate to a URL."""
        if not url:
            return {"error": "URL is required for navigate action"}

        # Validate URL
        try:
            parsed = urlparse(url)
            if parsed.scheme not in ("http", "https"):
                return {"error": "Only http and https URLs are supported"}
        except Exception:
            return {"error": "Invalid URL format"}

        # Check for blocked domains
        blocked_domains = ["localhost", "127.0.0.1", "0.0.0.0", "internal"]
        if any(d in parsed.netloc for d in blocked_domains):
            return {"error": "Access to internal/local URLs is not allowed"}

        page = await self._get_page()

        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30000)

            return {
                "success": True,
                "url": page.url,
                "status": response.status if response else None,
                "title": await page.title(),
            }
        except Exception as e:
            return {"error": f"Navigation failed: {e}"}

    async def _get_content(self) -> dict[str, Any]:
        """Get page content."""
        page = await self._get_page()

        try:
            # Get text content (limited to prevent huge responses)
            content = await page.evaluate("""
                () => {
                    const body = document.body;
                    if (!body) return '';
                    // Remove script and style elements
                    const clone = body.cloneNode(true);
                    clone.querySelectorAll('script, style, noscript').forEach(el => el.remove());
                    return clone.innerText.slice(0, 10000);
                }
            """)

            return {
                "success": True,
                "url": page.url,
                "title": await page.title(),
                "content": content,
            }
        except Exception as e:
            return {"error": f"Failed to get content: {e}"}

    async def _get_title(self) -> dict[str, Any]:
        """Get page title."""
        page = await self._get_page()

        try:
            return {
                "success": True,
                "url": page.url,
                "title": await page.title(),
            }
        except Exception as e:
            return {"error": f"Failed to get title: {e}"}

    async def _screenshot(self) -> dict[str, Any]:
        """Take a screenshot."""
        page = await self._get_page()

        try:
            # Take screenshot and encode as base64
            import base64

            screenshot_bytes = await page.screenshot(type="png")
            screenshot_b64 = base64.b64encode(screenshot_bytes).decode("utf-8")

            return {
                "success": True,
                "url": page.url,
                "screenshot": screenshot_b64,
                "format": "base64/png",
            }
        except Exception as e:
            return {"error": f"Failed to take screenshot: {e}"}

    async def _click(self, selector: str | None) -> dict[str, Any]:
        """Click an element."""
        if not selector:
            return {"error": "Selector is required for click action"}

        page = await self._get_page()

        try:
            await page.click(selector, timeout=5000)
            return {
                "success": True,
                "action": "click",
                "selector": selector,
            }
        except Exception as e:
            return {"error": f"Failed to click: {e}"}

    async def _type(self, selector: str | None, text: str | None) -> dict[str, Any]:
        """Type text into an element."""
        if not selector:
            return {"error": "Selector is required for type action"}
        if not text:
            return {"error": "Text is required for type action"}

        page = await self._get_page()

        try:
            await page.fill(selector, text, timeout=5000)
            return {
                "success": True,
                "action": "type",
                "selector": selector,
            }
        except Exception as e:
            return {"error": f"Failed to type: {e}"}

    async def close(self):
        """Close the browser."""
        if self._browser:
            await self._browser.close()
            self._browser = None
            self._context = None
