"""Unlock QuickManage Apidog docs with local Chrome/Edge; extract auth pages.

Never prints password or API secrets.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "scripts" / "_apidog_extract"
OUT.mkdir(parents=True, exist_ok=True)

load_dotenv(ROOT / ".env")
PASSWORD = os.environ.get("QUICKMANAGE_APIDOG_PASSWORD", "").strip()
if not PASSWORD:
    print("ERROR: QUICKMANAGE_APIDOG_PASSWORD not set", file=sys.stderr)
    sys.exit(1)
print("password_loaded=True len=", len(PASSWORD))

from playwright.sync_api import sync_playwright  # noqa: E402


def try_launch(p):
    last = None
    for channel in ("msedge", "chrome"):
        try:
            browser = p.chromium.launch(channel=channel, headless=True)
            print("launched_channel=", channel)
            return browser
        except Exception as exc:  # noqa: BLE001
            last = exc
            print("channel_fail", channel, type(exc).__name__)
    # bundled chromium if installed
    try:
        browser = p.chromium.launch(headless=True)
        print("launched_channel=chromium")
        return browser
    except Exception as exc:  # noqa: BLE001
        print("chromium_fail", type(exc).__name__, str(exc)[:200])
        raise last or exc


def main() -> None:
    with sync_playwright() as p:
        browser = try_launch(p)
        context = browser.new_context()
        page = context.new_page()
        page.goto("https://quickmanage.apidog.io/", wait_until="networkidle", timeout=120000)
        page.screenshot(path=str(OUT / "01_gate.png"), full_page=True)
        title = page.title()
        body_text = page.inner_text("body")[:500]
        print("title=", title)
        print("body_preview=", body_text.replace(PASSWORD, "***")[:400])

        # Find password input
        password_input = page.locator('input[type="password"]').first
        if password_input.count() == 0:
            # maybe already unlocked?
            print("no_password_input; dumping links")
        else:
            password_input.fill(PASSWORD)
            # Click View / submit
            clicked = False
            for sel in (
                'button:has-text("View")',
                'button:has-text("Submit")',
                'button:has-text("Enter")',
                'button[type="submit"]',
                'text=View',
            ):
                loc = page.locator(sel)
                if loc.count():
                    loc.first.click()
                    clicked = True
                    print("clicked=", sel)
                    break
            if not clicked:
                password_input.press("Enter")
                print("pressed_enter")

            page.wait_for_timeout(3000)
            try:
                page.wait_for_load_state("networkidle", timeout=60000)
            except Exception:
                pass

        page.screenshot(path=str(OUT / "02_after_password.png"), full_page=True)
        text = page.inner_text("body")
        (OUT / "02_body.txt").write_text(text.replace(PASSWORD, "***"), encoding="utf-8")
        print("after_len=", len(text))
        print("still_password_gate=", "requires a password" in text.lower())

        # Collect nav links
        hrefs = page.eval_on_selector_all(
            "a[href]",
            "els => els.map(e => ({href: e.getAttribute('href'), text: (e.innerText||'').trim()})).filter(x => x.href)",
        )
        (OUT / "03_links.json").write_text(json.dumps(hrefs, indent=2), encoding="utf-8")
        print("links=", len(hrefs))

        # Also capture network for openapi/export
        auth_hits = []
        endpoint_hits = []

        def on_response(resp):
            url = resp.url
            low = url.lower()
            if any(k in low for k in ("token", "oauth", "auth", "openapi", "swagger", "export")):
                auth_hits.append({"url": url, "status": resp.status})
            if "/api/" in low and "apidog.com" in low:
                endpoint_hits.append({"url": url, "status": resp.status})

        page.on("response", on_response)

        # Try common doc paths and search sidebar for Auth
        candidates = [
            "https://quickmanage.apidog.io/",
            "https://quickmanage.apidog.io/llms.txt",
            "https://quickmanage.apidog.io/llms-full.txt",
            "https://quickmanage.apidog.io/sitemap.xml",
        ]
        # From visible links, prioritize auth-ish
        for item in hrefs:
            h = item.get("href") or ""
            t = (item.get("text") or "").lower()
            if h.startswith("/") and any(
                k in t or k in h.lower()
                for k in ("auth", "token", "oauth", "login", "credential", "getting", "intro", "overview")
            ):
                candidates.append("https://quickmanage.apidog.io" + h if h.startswith("/") else h)

        # Dedup preserve order
        seen = set()
        uniq = []
        for u in candidates:
            if u not in seen:
                seen.add(u)
                uniq.append(u)

        pages_out = []
        for url in uniq[:40]:
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(1500)
                body = page.inner_text("body")
                safe = body.replace(PASSWORD, "***")
                slug = re.sub(r"[^a-zA-Z0-9]+", "_", url)[-80:]
                (OUT / f"page_{slug}.txt").write_text(safe, encoding="utf-8")
                pages_out.append(
                    {
                        "url": url,
                        "status": resp.status if resp else None,
                        "len": len(body),
                        "has_password_gate": "requires a password" in body.lower(),
                        "preview": safe[:300],
                    }
                )
                print("fetched", url, "status", resp.status if resp else None, "len", len(body))
            except Exception as exc:  # noqa: BLE001
                print("fetch_fail", url, type(exc).__name__)

        (OUT / "04_pages_index.json").write_text(json.dumps(pages_out, indent=2), encoding="utf-8")
        (OUT / "05_network_authish.json").write_text(json.dumps(auth_hits[:200], indent=2), encoding="utf-8")
        (OUT / "06_network_apidog_api.json").write_text(
            json.dumps(endpoint_hits[:200], indent=2), encoding="utf-8"
        )

        # Try to expand all sidebar tree and collect more links
        try:
            page.goto("https://quickmanage.apidog.io/", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2000)
            # click expand icons if any
            for _ in range(5):
                toggles = page.locator('[aria-expanded="false"]')
                n = toggles.count()
                if not n:
                    break
                for i in range(min(n, 20)):
                    try:
                        toggles.nth(i).click(timeout=1000)
                    except Exception:
                        pass
                page.wait_for_timeout(500)
            hrefs2 = page.eval_on_selector_all(
                "a[href]",
                "els => els.map(e => ({href: e.getAttribute('href'), text: (e.innerText||'').trim()}))",
            )
            (OUT / "07_links_expanded.json").write_text(json.dumps(hrefs2, indent=2), encoding="utf-8")
            print("expanded_links=", len(hrefs2))
        except Exception as exc:  # noqa: BLE001
            print("expand_fail", type(exc).__name__)

        # Save cookies (names only + whether value present)
        cookies = context.cookies()
        cookie_meta = [
            {"name": c["name"], "domain": c.get("domain"), "value_len": len(c.get("value") or "")}
            for c in cookies
        ]
        (OUT / "08_cookies_meta.json").write_text(json.dumps(cookie_meta, indent=2), encoding="utf-8")
        print("cookies=", cookie_meta)

        # Persist storage state without printing secrets
        context.storage_state(path=str(OUT / "09_storage_state.json"))
        browser.close()
        print("done")


if __name__ == "__main__":
    main()
