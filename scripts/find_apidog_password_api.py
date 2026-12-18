"""Find Apidog password-verify endpoint from assets (no password printed)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
pw = os.environ.get("QUICKMANAGE_APIDOG_PASSWORD", "").strip()
assert pw, "QUICKMANAGE_APIDOG_PASSWORD missing"
print("password_loaded=True len=", len(pw))

js_url = "https://file-assets.apidog.com/docs-site/v1/assets/prepareDocsConfigScript-C-w5SdQE.js"
js = requests.get(js_url, timeout=60).text
print("js_len", len(js))
out = ROOT / "scripts" / "_apidog_prepare.js"
out.write_text(js, encoding="utf-8")

# Interesting strings
for pat in [
    r"password[^\"']{0,40}",
    r"verify[^\"']{0,40}",
    r"/api/v[^\"']+",
    r"online[^\"']{0,40}",
    r"doc-site[^\"']{0,40}",
    r"PASSWORD[^\"']{0,40}",
]:
    hits = re.findall(pat, js, re.I)
    uniq = sorted(set(hits))[:20]
    if uniq:
        print("\nPAT", pat, "count", len(hits))
        for h in uniq[:15]:
            print(" ", h[:100])

# Also try guessing verify endpoints
base = "https://api.apidog.com"
candidates = [
    f"{base}/api/v1/online-docs/{751245}/verify-password",
    f"{base}/api/v1/projects/{910301}/online-docs/verify-password",
    f"{base}/api/v1/docs/online/{751245}/password",
    f"{base}/api/v1/apidocs/{751245}/verify-password",
    f"{base}/api/v1/online/{751245}/verify-password",
    f"{base}/api/v1/doc-sites/{751245}/verify-password",
]
session = requests.Session()
for url in candidates:
    for method in ("POST", "GET"):
        try:
            if method == "POST":
                r = session.post(url, json={"password": pw}, timeout=20)
            else:
                r = session.get(url, params={"password": "x"}, timeout=20)
            print(method, url, "->", r.status_code, r.headers.get("content-type"), len(r.content))
            if r.status_code not in (404, 405) and len(r.content) < 500:
                print("  body_snip", r.text[:200].replace(pw, "***"))
        except requests.RequestException as e:
            print(method, url, "ERR", type(e).__name__)
