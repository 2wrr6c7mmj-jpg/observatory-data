"""probe の枝だけに置く診断。1 つの URL を 1 回だけ読み、ボット対策の判定がどの語で付いたかを注釈に出す。
本文は保存しない。"""
import re
import sys

from collectors import polite
from nk.probe_fetch import UA

url = sys.argv[1]
r = polite.check_robots(url, UA)
print(f"::notice title=nk-diag robots::{r.reason} allowed={r.allowed} verified={r.verified}")
if not r.allowed:
    sys.exit(0)
resp = polite.raw_get(url, UA)
text = resp.body.decode("utf-8", errors="replace")
low = text[:30000].lower()
hits = [m for m in polite.CHALLENGE_MARKERS if m in low]
ctx = []
for m in hits:
    i = low.find(m)
    ctx.append(f"{m!r}@{i}: " + re.sub(r"\s+", " ", text[max(0, i - 120):i + 160]))
title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
hdr = {k: v for k, v in resp.headers.items() if k in ("server", "content-type", "cf-mitigated", "cf-ray", "via", "x-cache", "content-length", "x-iinfo", "x-cdn")}
print(f"::notice title=nk-diag page::status={resp.status} bytes={len(resp.body)} final={resp.url} headers={hdr} "
      f"title={title.group(1).strip()[:80] if title else None!r} has_kitachosen={'北朝鮮' in text} "
      f"cf_mitigated={resp.headers.get('cf-mitigated')!r} markers={hits}")
for c in ctx:
    print("::notice title=nk-diag marker::" + c.replace("%", "%25").replace("\n", " ")[:600])
