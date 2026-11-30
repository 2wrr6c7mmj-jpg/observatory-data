"""Links from what the site shows to the publishers' own pages.

Only http(s) URLs of outside publishers pass. The site's own back end (GitHub, the Pages hosts, Workers, the data
stores) is dropped: a link on the screen leads to the publisher, never to how the site is run.
"""
from __future__ import annotations

from urllib.parse import urlsplit

MAX_LINKS = 5
# hosts of the site's back end; a host equal to one of these or under it is dropped
BACKEND_HOSTS = ('github.com', 'github.io', 'githubusercontent.com', 'githubassets.com', 'pages.dev', 'workers.dev',
                 'r2.dev', 'r2.cloudflarestorage.com', 'cloudflarestorage.com')


def external(url):
    """The URL when it is an http(s) URL of an outside publisher; otherwise None."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or any(c.isspace() for c in url):
        return None
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower().rstrip('.')
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not host or '@' in parts.netloc or '.' not in host:
        return None
    if any(host == h or host.endswith('.' + h) for h in BACKEND_HOSTS):
        return None
    return url


def link(label, url, at=None):
    """{label, url, at?}, or None when the URL does not pass ``external``."""
    url = external(url)
    if not url or not label:
        return None
    return {'label': str(label), 'url': url, **({'at': at} if at else {})}


def cap(links, limit=MAX_LINKS):
    """The links without None and repeated URLs, at most ``limit``, in the order given."""
    out, seen = [], set()
    for x in links:
        if x and x['url'] not in seen:
            seen.add(x['url'])
            out.append(x)
        if len(out) >= limit:
            break
    return out
