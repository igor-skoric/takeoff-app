"""Fetch key Apidog .md pages using saved storage state (no password print)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "scripts" / "_apidog_extract"
STATE = OUT / "09_storage_state.json"

PAGES = [
    "https://quickmanage.apidog.io/access-token-16722191e0.md",
    "https://quickmanage.apidog.io/access-token-16722191e0",
    "https://quickmanage.apidog.io/trips-search-16749911e0.md",
    "https://quickmanage.apidog.io/drivers-search-22431650e0.md",
    "https://quickmanage.apidog.io/users-search-25738271e0.md",
    "https://quickmanage.apidog.io/list-webhook-subscriptions-27082413e0.md",
]


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(storage_state=str(STATE))
        page = context.new_page()
        results = []
        for url in PAGES:
            resp = page.goto(url, wait_until="networkidle", timeout=90000)
            content = page.content()
            text = page.inner_text("body")
            # Prefer raw markdown if page is plain
            if url.endswith(".md"):
                # Playwright may wrap; try response body
                try:
                    raw = resp.text() if resp else text
                except Exception:
                    raw = text
                name = url.rsplit("/", 1)[-1]
                path = OUT / f"md_{name}"
                path.write_text(raw, encoding="utf-8")
                results.append({"url": url, "status": resp.status if resp else None, "file": str(path), "len": len(raw)})
                print("md", name, "status", resp.status if resp else None, "len", len(raw))
            else:
                name = url.rsplit("/", 1)[-1] + ".html.txt"
                path = OUT / f"html_{name}"
                path.write_text(text, encoding="utf-8")
                results.append({"url": url, "status": resp.status if resp else None, "file": str(path), "len": len(text)})
                print("html", name, "status", resp.status if resp else None, "len", len(text))

        # Also scrape access token page for request samples via network/API content in DOM
        page.goto("https://quickmanage.apidog.io/access-token-16722191e0", wait_until="networkidle")
        page.wait_for_timeout(2000)
        # dump pre/code blocks
        blocks = page.eval_on_selector_all(
            "pre, code, [class*='request'], [class*='example']",
            "els => els.map(e => (e.innerText||'').trim()).filter(Boolean).slice(0, 80)",
        )
        (OUT / "access_token_blocks.json").write_text(json.dumps(blocks, indent=2), encoding="utf-8")
        print("code_blocks", len(blocks))
        for b in blocks[:30]:
            safe = re.sub(r"(client_secret|password|access_token)[\"']?\s*[:=]\s*[\"'][^\"']+[\"']", r"\1=***", b, flags=re.I)
            print("---")
            print(safe[:500])

        (OUT / "fetch_md_index.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
