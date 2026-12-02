"""One-off probe (2026-12-02): can a GitHub runner reach the Russian MoD navigational warnings pages?

Reads robots.txt through collectors.polite, then each page once, and prints the outcome as annotations.
Nothing is stored. A bot challenge or a refused connection is reported, not worked around."""
from __future__ import annotations

import re
import socket
import urllib.error
import urllib.request

from collectors.polite import SourceBlocked, require_allowed

UA = "observatory-data/1"
PAGES = [
    "https://structure.mil.ru/structure/forces/hydrographic/info/navwar.htm",
    "https://mil.ru/navigation.htm",
]


def note(title: str, msg: str) -> None:
    print(f"::notice title={title}::{msg}")


def main() -> int:
    for host in ("structure.mil.ru", "mil.ru"):
        try:
            note("dns", f"{host} -> {sorted({a[4][0] for a in socket.getaddrinfo(host, 443)})}")
        except OSError as e:
            note("dns", f"{host} failed: {e}")
    for url in PAGES:
        try:
            verdict = require_allowed(url, UA)
            note("robots", f"{url}: allowed ({verdict.reason})")
        except SourceBlocked as e:
            note("robots", f"{url}: blocked or unverifiable ({type(e).__name__}: {e})")
            continue
        except Exception as e:  # report every failure kind
            note("robots", f"{url}: {type(e).__name__} {e}")
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read(2_000_000)
                text = body.decode(r.headers.get_content_charset() or "utf-8", "replace")
                title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
                links = re.findall(r'href="([^"]+)"', text)
                prip = [l for l in links if re.search(r"prip|nav_war|navwar|navarea", l, re.I)]
                note("page", f"{url}: HTTP {r.status} {len(body)} bytes, title={title.group(1).strip()[:80] if title else None}, "
                             f"ПРИП in text={text.count('ПРИП')}, NAVAREA={text.count('NAVAREA')}, warning links={len(prip)} {prip[:8]}")
        except urllib.error.HTTPError as e:
            note("page", f"{url}: HTTP {e.code} {e.reason}")
        except Exception as e:
            note("page", f"{url}: {type(e).__name__} {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
