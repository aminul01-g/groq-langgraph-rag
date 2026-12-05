#!/usr/bin/env python3
"""Export the demo page as a static site for Cloudflare Pages.

Usage:
    python scripts/export_demo.py --api-base https://grounded-rag-demo.onrender.com

Writes demo-site/index.html + demo-site/config.js. Deploy with:
    wrangler pages deploy demo-site --project-name grounded-rag-demo
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from grounded.demo_page import DEMO_HTML


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-base", default="", help="Backend origin, e.g. https://svc.onrender.com"
    )
    parser.add_argument("--out", type=Path, default=Path("demo-site"))
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    config = f"window.API_BASE = {json.dumps(args.api_base)};\n"
    html = DEMO_HTML.replace("<script>", '<script src="config.js"></script>\n<script>', 1)
    (args.out / "config.js").write_text(config, encoding="utf-8")
    (args.out / "index.html").write_text(html, encoding="utf-8")
    print(f"Wrote {args.out}/index.html and {args.out}/config.js (API_BASE={args.api_base!r})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
