"""Photograph one screen in Chromium, held still: no animations, reduced motion, a fixed clock, time zone and locale."""

import os
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

STILL = "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important;scroll-behavior:auto!important}"
HEIGHT = 900
TIMEOUT = 45_000  # ms for a page load or a click
QUIET, QUIET_CAP = 0.5, 10  # seconds without requests that count as settled, and the most to wait for it
PAUSE = 600_000  # ms after the start the browser clock stops at, before the picture
SKIP = ("logout", "/static/", "/media/", ".pdf", ".csv", ".xlsx", ".zip", "download")
LINKS = """() => [...document.querySelectorAll('a[href]')].map(a => new URL(a.getAttribute('href'), location.href))
  .filter(u => u.origin === location.origin).map(u => u.pathname + u.search)"""


@dataclass
class Shot:
    """What one visit saw: the HTTP status, script errors, failed requests, sideways scrolling, or why it failed."""

    status: int = 0
    errors: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    wide: int = 0
    error: str = ""

    def problems(self):
        """Return the problems as (kind, detail) pairs."""
        found = [("status", str(self.status))] if self.status >= 400 else []
        found += [("script error", error) for error in self.errors] + [("failed request", item) for item in self.failed]
        return found + ([("sideways scrolling", f"{self.wide} px wider than the window")] if self.wide > 0 else [])


class Camera:
    """One Chromium for the whole run; each picture gets a fresh context with the same clock, zone and locale."""

    def __init__(self, playwright, start):
        """Launch Chromium; start (ms since the epoch) is the browser clock of every page."""
        self.browser, self.start = playwright.chromium.launch(), start

    def context(self, width, language, state=None):
        """Return a new browser context at width, in language, logged in when state holds the login cookies."""
        context = self.browser.new_context(
            viewport={"width": width, "height": HEIGHT}, device_scale_factor=1, locale=language or "en-US", timezone_id="UTC",
            reduced_motion="reduce", storage_state=state, extra_http_headers={"Accept-Language": language} if language else None,
        )
        context.clock.install(time=self.start / 1000)
        return context

    def login(self, base, login, language):
        """Log in through the login page and return the cookies; raise RuntimeError when the page stays on the login form."""
        context = self.context(1440, language)
        page = context.new_page()
        try:
            page.goto(base + login["page"], timeout=TIMEOUT)
            for name, variable in login["fields"].items():
                page.fill(f"[name='{name}']", os.environ.get(variable, ""))
            with page.expect_navigation(timeout=TIMEOUT):
                page.press(f"[name='{list(login['fields'])[-1]}']", "Enter")
            if urlsplit(page.url).path == login["page"]:
                raise RuntimeError(f"login at {login['page']} failed: check the variables {', '.join(login['fields'].values())}")
            return context.storage_state()
        finally:
            context.close()

    def links(self, base, path, language, state=None):
        """Return the paths of the same-site links on the page at path, without logout, downloads and static files."""
        context = self.context(1440, language, state)
        try:
            page = context.new_page()
            page.goto(base + path, timeout=TIMEOUT)
            return {link for link in page.evaluate(LINKS) if not any(word in link.lower() for word in SKIP)}
        finally:
            context.close()

    def shoot(self, base, screen, target, state=None):
        """Photograph screen (a Screen) from the server at base into the file target; return the Shot."""
        context = self.context(screen.width, screen.language, state)
        shot, busy = Shot(), set()
        page = context.new_page()
        page.on("pageerror", lambda error: shot.errors.append(str(error).splitlines()[0][:200]))
        page.on("request", busy.add)
        page.on("requestfinished", busy.discard)
        page.on("requestfailed", lambda request: (busy.discard(request), shot.failed.append(f"{request.url} ({request.failure})")))
        page.on("response", lambda response: response.status >= 400 and response.request.resource_type != "document"
                and shot.failed.append(f"{response.status} {response.url}"))
        try:
            visit(page, base, screen, shot, busy)
            if not shot.error:
                page.clock.pause_at(self.start / 1000 + PAUSE / 1000)
                page.clock.run_for(3000)  # timers that pause_at fired once and that chain more run to their end
                page.wait_for_timeout(100)
                shot.wide = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                page.screenshot(path=str(target), full_page=True, animations="disabled", caret="hide")
        except Exception as error:  # a page that crashes or times out is reported, the run goes on
            shot.error = str(error).splitlines()[0]
        finally:
            context.close()
        shot.errors, shot.failed = ([item.replace(base, "") for item in found] for found in (shot.errors, shot.failed))
        return shot

    def close(self):
        """Close Chromium."""
        self.browser.close()


def visit(page, base, screen, shot, busy):
    """Open the screen's page, click the first visible match of each selector in order, wait until settled; a failure goes in shot.error."""
    response = page.goto(base + screen.path, timeout=TIMEOUT)
    shot.status = response.status if response else 0
    if screen.login_page and urlsplit(page.url).path == screen.login_page:
        shot.error = "the page sent the browser to the login page"
        return
    settle(page, busy)
    page.add_style_tag(content=STILL)
    for selector in screen.click:
        page.locator(selector).filter(visible=True).first.click(timeout=TIMEOUT)
        settle(page, busy)
    if not screen.click:  # an input focused on load draws a caret and ring that differ per load
        page.evaluate("document.activeElement && document.activeElement.blur()")
    page.evaluate("document.fonts.ready.then(() => true)")


def settle(page, busy):
    """Wait until no request has been open for QUIET seconds, at most QUIET_CAP seconds."""
    end, quiet_since = time.monotonic() + QUIET_CAP, time.monotonic()
    while time.monotonic() < end:
        page.wait_for_timeout(100)
        if busy:
            quiet_since = time.monotonic()
        elif time.monotonic() - quiet_since >= QUIET:
            return
