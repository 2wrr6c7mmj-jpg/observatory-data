"""The static copy of the site's news list (the 報道 screen's last 24 hours).

The site's /api/feeds is served by a Cloudflare Worker whose daily allowance (100,000 requests) is shared with
NOTAM Watch's scheduled publishing. The site clock's hourly translation (tools/site_clock.sh) reads /api/feeds once
and writes this copy to docs/data/feeds/latest.json (GitHub Pages). The 報道 screen reads the copy first and the
Worker only when the copy is old; the readers here (briefing, exercises, ew2, transits) read the copy the same way,
so the morning briefing does not depend on the Worker's allowance.

The copy has the shape of /api/feeds ({records, sources, servedAt, mode, revision, translation}), with two
differences:
- each summary is cut to SUMMARY_MAX characters (some feeds put the start of the article body in their
  description; the copy keeps the headline, a summary-length extract and the link to the publisher);
- headlines that this run translated and the site has not taken in yet carry their translation (titleJa).
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

SITE_FEED = 'https://observatory-watch.pages.dev/api/feeds'
COPY_PATH = Path(__file__).resolve().parent.parent / 'docs' / 'data' / 'feeds' / 'latest.json'
SUMMARY_MAX = 600
MAX_AGE_H = 2          # older than this, a reader asks the site instead
UA = 'observatory-data/1'


def get_json(url, timeout=60):
    req = urllib.request.Request(url, headers={'Accept': 'application/json', 'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(30_000_000).decode('utf-8'))


def clip(text, limit=SUMMARY_MAX):
    """``text`` cut to ``limit`` characters at a space where there is one near the end, with an ellipsis."""
    if not isinstance(text, str) or len(text) <= limit:
        return text
    cut = text[:limit - 1]
    space = cut.rfind(' ')
    if space >= limit * 0.8:
        cut = cut[:space]
    return cut.rstrip() + '…'


def served_at(feed):
    v = feed.get('servedAt') if isinstance(feed, dict) else None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def records_of(feed):
    recs = feed.get('records') if isinstance(feed, dict) else None
    return [r for r in recs if isinstance(r, dict)] if isinstance(recs, list) else []


def make(feed, translations=None):
    """The copy of ``feed`` (an answer of /api/feeds), or None when it has no records or no servedAt.

    ``translations`` maps an original headline to its Japanese translation; a record without titleJa gets it."""
    recs, at = records_of(feed), served_at(feed)
    if not recs or at is None:
        return None
    translations = translations or {}
    out = []
    for r in recs:
        r = dict(r)
        if 'summary' in r:
            r['summary'] = clip(r['summary'])
        t = translations.get(r.get('title'))
        if not r.get('titleJa') and isinstance(t, str) and t.strip():
            r['titleJa'] = t.strip()
            r['translation'] = 'machine'
        out.append(r)
    copy = {k: v for k, v in feed.items() if k != 'records'}
    return {'records': out, **copy}


def dumps(copy):
    """JSON text with one record (and one source) per line, so that the hourly commits differ by a few lines."""
    head = {k: v for k, v in copy.items() if k not in ('records', 'sources')}
    parts = ['{"records":[\n', ',\n'.join(json.dumps(r, ensure_ascii=False, separators=(',', ':')) for r in copy['records'])]
    if 'sources' in copy:
        parts += ['\n],"sources":[\n',
                  ',\n'.join(json.dumps(s, ensure_ascii=False, separators=(',', ':')) for s in copy['sources'] or [])]
    parts.append('\n]')
    rest = json.dumps(head, ensure_ascii=False, separators=(',', ':'))[1:-1]
    if rest:
        parts.append(',' + rest)
    parts.append('}\n')
    return ''.join(parts)


def write(path, copy):
    """Write the copy (beside the file, then rename). An older copy than the one on disk is not written.
    Returns True when the file was written."""
    path = Path(path)
    old = read(path)
    if old is not None and (served_at(old) or 0) >= served_at(copy):
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(dumps(copy))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    return True


def read(path=COPY_PATH):
    try:
        with open(path, encoding='utf-8') as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if records_of(doc) and served_at(doc) else None


def load(max_age_h=MAX_AGE_H, path=COPY_PATH, fetch=None, now=None):
    """The news list for a reader: the copy when it is at most ``max_age_h`` hours old, else the site's /api/feeds,
    else the older copy (with a warning). Raises when none can be read.

    Returns (feed, where) with where = 'copy', 'site' or 'old copy'."""
    fetch = fetch or get_json
    now_ms = (now if now is not None else time.time()) * 1000
    copy = read(path)
    if copy is not None and now_ms - served_at(copy) <= max_age_h * 3600_000:
        return copy, 'copy'
    try:
        feed = fetch(SITE_FEED)
        if records_of(feed):
            return feed, 'site'
        err = 'no records'
    except Exception as e:  # the site is down or over its allowance: the older copy is better than nothing
        err = f'{type(e).__name__}: {e}'
    if copy is not None:
        age = (now_ms - served_at(copy)) / 3600_000
        print(f'::warning title=feed::the site feed could not be read ({err[:160]}); the copy of {age:.1f} h ago is used',
              file=sys.stderr)
        return copy, 'old copy'
    raise RuntimeError(f'no news list: the copy is missing and the site feed could not be read ({err[:160]})')
