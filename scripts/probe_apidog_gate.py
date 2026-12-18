"""Probe Apidog password gate (does not print the password)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

r = requests.get("https://quickmanage.apidog.io/", timeout=30)
print("status", r.status_code, "len", len(r.text))
print("set-cookie-keys", sorted({c.split("=")[0] for c in r.headers.get("Set-Cookie", "").split(",") if c}))

for needle in ("onlineId", "projectId", "PASSWORD", "verifyPassword", "docPassword"):
    idx = r.text.find(needle)
    print(needle, "found" if idx >= 0 else "missing", f"at={idx}")

# Remix/window context blobs
blobs = re.findall(r"window\.__[A-Z_]+__\s*=\s*(\{.*?\});?\s*</script>", r.text, re.S)
print("window_blobs", len(blobs))

# Look for API paths in JS strings
paths = sorted(set(re.findall(r"/api/[a-zA-Z0-9_./-]+", r.text)))
print("api_paths", paths[:50])

# Save HTML for offline inspection (no password in it)
out = ROOT / "scripts" / "_apidog_gate.html"
out.write_text(r.text, encoding="utf-8")
print("saved", out)
