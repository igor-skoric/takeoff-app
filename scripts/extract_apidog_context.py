"""Extract Apidog remix/loader context from gate HTML (no password)."""

from __future__ import annotations

import json
import re
from pathlib import Path

html = Path(__file__).resolve().parent.joinpath("_apidog_gate.html").read_text(encoding="utf-8")

# Script srcs
srcs = re.findall(r'<script[^>]+src="([^"]+)"', html)
print("scripts", len(srcs))
for s in srcs:
    print(" ", s)

# Find JSON-ish context near visibilitySettings
m = re.search(r"visibilitySettings.{0,500}", html)
print("\nvisibility snippet:\n", m.group(0) if m else None)

# Try to find Remix context in script tags
for i, block in enumerate(re.findall(r"<script[^>]*>(.*?)</script>", html, re.S)):
    if "onlineId" in block or "visibilitySettings" in block or "PASSWORD" in block:
        print(f"\n--- script block {i} len={len(block)} ---")
        # print trimmed, redact nothing sensitive in public HTML
        print(block[:4000])
        if len(block) > 4000:
            print("...[truncated]...")
            print(block[-2000:])
