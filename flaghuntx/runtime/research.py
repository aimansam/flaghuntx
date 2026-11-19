"""Read-only web research for agents: keyless search + page fetch, for CVE/advisory lookup.

This reaches third-party sites, so it is strictly read-only reference material. An SSRF guard
rejects non-public hosts (loopback, private, link-local, cloud-metadata ranges) so the tool
can't be turned against internal infrastructure. No user data is ever sent — only the query
or the URL, with a generic User-Agent.
"""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import socket
from html import unescape
from urllib.parse import parse_qs, urlparse

import httpx

log = logging.getLogger(__name__)

# A mainstream browser UA: many reference sites reject obvious bot agents. We send no user
# or project data — only the query/URL.
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0.0.0 Safari/537.36")
SEARCH_URL = "https://html.duckduckgo.com/html/"


def _host_is_public(host: str | None) -> bool:
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for *_, sockaddr in infos:
        try:
            ip = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=20, follow_redirects=True, headers={"User-Agent": UA})


async def _request(method: str, url: str, **kw) -> httpx.Response:
    """One request with a single retry on transient transport/timeout errors."""
    last: Exception | None = None
    for attempt in range(2):
        try:
            async with _client() as c:
                r = await c.request(method, url, **kw)
                r.raise_for_status()
                return r
        except (httpx.TransportError, httpx.TimeoutException) as e:
            last = e
            await asyncio.sleep(1.5)
        except httpx.HTTPStatusError:
            raise
    raise last if last else RuntimeError("request failed")


def _decode_ddg(href: str) -> str:
    """DuckDuckGo wraps result links as /l/?uddg=<encoded-target>."""
    if "uddg=" in href:
        q = parse_qs(urlparse(href).query)
        if q.get("uddg"):
            return q["uddg"][0]
    return href if href.startswith("http") else "https:" + href if href.startswith("//") else href


async def web_search(query: str, max_results: int = 8) -> str:
    try:
        r = await _request("POST", SEARCH_URL, data={"q": query})
        html = r.text
    except Exception as e:  # noqa: BLE001
        return f"[search error] {type(e).__name__}: {e} — rely on local analysis if this persists"

    links = re.findall(r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                       html, re.S)
    snippets = re.findall(r'class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>', html, re.S)
    if not links:
        return "[no results]"

    def clean(s: str) -> str:
        return unescape(re.sub(r"<[^>]+>", "", s)).strip()

    out = []
    for i, (href, title) in enumerate(links[:max_results]):
        snip = clean(snippets[i]) if i < len(snippets) else ""
        out.append(f"{i+1}. {clean(title)}\n   {_decode_ddg(href)}\n   {snip[:300]}")
    return "\n".join(out)


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|head|nav|footer)\b.*?</\1>", " ", html)
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"[ \t]*\n\s*\n\s*", "\n\n", unescape(html)).strip()


async def web_fetch(url: str, limit: int = 6000) -> str:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return "[blocked] only http/https URLs are allowed"
    if not _host_is_public(p.hostname):
        return "[blocked] host is non-public (loopback/private/link-local); research only reaches public sites"
    try:
        r = await _request("GET", url)
        ctype = r.headers.get("content-type", "")
        text = r.text
    except Exception as e:  # noqa: BLE001
        return f"[fetch error] {type(e).__name__}: {e}"
    if "html" in ctype.lower() or text.lstrip()[:1] == "<":
        text = _html_to_text(text)
    if len(text) > limit:
        text = text[:limit] + f"\n... [truncated at {limit} chars]"
    return text or "[empty response]"
