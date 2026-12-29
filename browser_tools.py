"""Read static text and link destinations from explicitly permitted HTTPS pages."""

import os
from urllib.parse import urldefrag, urlsplit

from playwright.async_api import async_playwright


def allowed(url, host=None):
    try:
        parsed = urlsplit(url)
        allowed_hosts = {
            h.strip().lower() for h in os.getenv("SCRAPER_HOSTS", "").split(",") if h.strip()
        }
        return bool(
            parsed.scheme == "https"
            and parsed.hostname in allowed_hosts
            and parsed.netloc.lower() == parsed.hostname
            and (host is None or parsed.hostname == host)
            and not any(c.isspace() or c == chr(92) for c in url)
        )
    except ValueError:
        return False


class BrowserManager:
    async def __aenter__(self):
        self.driver = await async_playwright().start()
        try:
            self.browser = await self.driver.chromium.launch(
                headless=True, executable_path=os.getenv("CHROMIUM_PATH") or None
            )
            self.page = await self.browser.new_page(
                java_script_enabled=False,
                service_workers="block",
                accept_downloads=False,
            )
            await self.page.context.route("**/*", self._route)
            return self
        except BaseException:
            await self.driver.stop()
            raise

    async def __aexit__(self, *args):
        try:
            await self.browser.close()
        finally:
            await self.driver.stop()

    async def _route(self, route):
        req = route.request
        if (
            req.method != "GET"
            or req.resource_type != "document"
            or req.frame != self.page.main_frame
            or not allowed(req.url, self.host)
        ):
            return await route.abort()
        response = await route.fetch(max_redirects=0, timeout=12000)
        if response.status != 200 or "text/html" not in response.headers.get("content-type", ""):
            return await route.abort()
        await route.fulfill(response=response)

    async def read(self, url):
        if not allowed(url):
            raise ValueError("URL outside configured hosts")
        self.host = urlsplit(url).hostname
        await self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
        return await self.snapshot(url)

    async def snapshot(self, url):
        # Fixed selectors. Only bounded visible text goes to the planner.
        text = (await self.page.locator("body").inner_text(timeout=3000))[:12000]
        anchors = await self.page.locator("a[href]").evaluate_all(
            "nodes => nodes.slice(0,80).map(a=>[a.innerText.slice(0,120),a.href])"
        )
        host = urlsplit(url).hostname
        links = [
            {"label": label, "url": urldefrag(link)[0]}
            for label, link in anchors
            if label and allowed(link, host)
        ]
        return {"text": text, "links": links}
