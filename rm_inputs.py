"""Reading URL lists from uploads, pasted text, and sitemaps."""

from __future__ import annotations

import io
import re
from typing import Iterable

import pandas as pd
import requests

from rm_core import clean_list

AS_URL = "URLs or paths"
AS_PRODUCT = "Shopify product handles"
AS_COLLECTION = "Shopify collection handles"
AS_PAGE = "Shopify page handles"
AS_FILENAME = "Image filenames or URLs"

PAGE_VALUE_KINDS = [AS_URL, AS_PRODUCT, AS_COLLECTION, AS_PAGE]

_LOC = re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\]]+?)\s*(?:\]\]>)?\s*</loc>", re.I)
_URL_HEADERS = ("address", "url", "loc", "link", "redirect from", "from", "source", "path", "handle", "image src", "src", "page")
USER_AGENT = "RedirectMapper/1.0"


def parse_text(text: str) -> list[str]:
    """One URL per line. Tabs and commas also split, so a pasted column works."""
    return clean_list(re.split(r"[\n\r\t,]+", text or ""))


def urls_from_sitemap(xml: str) -> list[str]:
    return clean_list(match.replace("&amp;", "&") for match in _LOC.findall(xml or ""))


def read_upload(name: str, data: bytes):
    """Return ('list', [urls]) for text and XML, or ('table', DataFrame) for sheets."""
    lower = name.lower()
    if lower.endswith((".xlsx", ".xls")):
        return "table", pd.read_excel(io.BytesIO(data), dtype=str).fillna("")
    text = _decode(data)
    if lower.endswith(".xml") or text.lstrip().startswith("<?xml") or "<urlset" in text[:2000]:
        return "list", urls_from_sitemap(text)
    if lower.endswith(".txt"):
        return "list", parse_text(text)
    return "table", _read_delimited(text)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(encoding)
        except (UnicodeDecodeError, UnicodeError):
            continue
    return data.decode("utf-8", errors="replace")


def _read_delimited(text: str) -> pd.DataFrame:
    def load(header):
        return pd.read_csv(
            io.StringIO(text), dtype=str, keep_default_na=False, sep=None, engine="python", header=header
        )

    try:
        frame = load(0)
    except Exception:
        frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, header=0)
    # A file with no header row: the "header" is itself a URL or path.
    if any(_looks_like_url(str(col)) for col in frame.columns):
        frame = load(None)
        frame.columns = [f"Column {i + 1}" for i in range(frame.shape[1])]
    frame.columns = [str(col).strip() for col in frame.columns]
    return frame


def _looks_like_url(value: str) -> bool:
    return bool(re.match(r"^(https?://|/)\S+", value.strip(), re.I))


def guess_column(frame: pd.DataFrame, prefer: Iterable[str] = ()) -> str:
    """Pick the column most likely to hold URLs."""
    columns = list(frame.columns)
    lowered = {str(col).lower(): col for col in columns}
    for name in list(prefer) + list(_URL_HEADERS):
        if name in lowered:
            return lowered[name]
    best, best_score = columns[0], -1.0
    sample = frame.head(200)
    for col in columns:
        values = sample[col].astype(str)
        score = values.map(_looks_like_url).mean() if len(values) else 0
        if score > best_score:
            best, best_score = col, score
    return best


def values_to_urls(values: Iterable, kind: str) -> list[str]:
    """Turn a column of handles into paths, or pass URLs straight through."""
    items = clean_list(values)
    prefix = {AS_PRODUCT: "/products/", AS_COLLECTION: "/collections/", AS_PAGE: "/pages/"}.get(kind)
    if not prefix:
        return items
    return [prefix + item.strip("/").split("/")[-1] for item in items]


def fetch_sitemap(url: str, max_children: int = 60, timeout: int = 20) -> list[str]:
    """Download a sitemap. Follows one level of sitemap index.

    Raises ValueError with a readable message when the sitemap cannot be read,
    for example on a password-protected staging store.
    """
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    if not re.search(r"\.xml(\.gz)?($|\?)", url, re.I):
        url = url.rstrip("/") + "/sitemap.xml"
    first = _get(url, timeout)
    if "<sitemapindex" in first[:2000].lower() or "<sitemap>" in first.lower():
        children = urls_from_sitemap(first)[:max_children]
        urls: list[str] = []
        for child in children:
            try:
                urls.extend(urls_from_sitemap(_get(child, timeout)))
            except ValueError:
                continue
        return clean_list(urls)
    urls = urls_from_sitemap(first)
    if not urls:
        raise ValueError("No <loc> entries found. The address may not be a sitemap, or the site is password-protected.")
    return urls


def _get(url: str, timeout: int) -> str:
    try:
        response = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
    except requests.RequestException as error:
        raise ValueError(f"Could not reach {url}: {error.__class__.__name__}") from error
    if response.status_code != 200:
        raise ValueError(f"{url} returned HTTP {response.status_code}.")
    return response.text


# ---------------------------------------------------------------------------
# Status codes: from a crawl file, or by asking the live site
# ---------------------------------------------------------------------------

ALL_REDIRECTS = "No status column: every row is a redirect (301)"
ALL_NOT_FOUND = "No status column: every row is a 404"
NO_TARGET = "No redirect target column"

_STATUS_HEADERS = ("status code", "response code", "http status code", "http status", "status", "code")
_TARGET_HEADERS = ("redirect url", "redirect uri", "redirect to", "redirect target", "location", "target", "destination", "final url", "to")


def guess_status_columns(frame: pd.DataFrame) -> tuple[str, str, str]:
    """(url column, status choice, target choice) for a crawl export or redirect list."""
    lowered = {str(col).lower(): col for col in frame.columns}
    url_column = guess_column(frame, prefer=("address", "url", "redirect from", "from", "source", "old url"))
    target = next((lowered[name] for name in _TARGET_HEADERS if name in lowered and lowered[name] != url_column), NO_TARGET)
    status = next((lowered[name] for name in _STATUS_HEADERS if name in lowered), None)
    if status is None:
        status = ALL_REDIRECTS if target != NO_TARGET else ALL_NOT_FOUND
    return url_column, status, target


def status_rows(frame: pd.DataFrame, url_column: str, status_choice: str, target_choice: str) -> list[tuple]:
    """(url, status, target) rows from an uploaded table."""
    urls = frame[url_column].astype(str)
    if status_choice == ALL_REDIRECTS:
        statuses = ["301"] * len(frame)
    elif status_choice == ALL_NOT_FOUND:
        statuses = ["404"] * len(frame)
    else:
        statuses = frame[status_choice].astype(str)
    targets = [""] * len(frame) if target_choice == NO_TARGET else frame[target_choice].astype(str)
    return list(zip(urls, statuses, targets))


def check_statuses(urls: Iterable[str], base_url: str = "", workers: int = 8, timeout: int = 15, progress=None) -> list[tuple]:
    """Ask the live site for each URL once, without following redirects.

    Returns (url, status, redirect target) rows in the order given. A URL that
    cannot be reached gets status 0. ``progress`` is called with (done, total).
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    base = base_url.strip().rstrip("/")
    if base and not re.match(r"^https?://", base, re.I):
        base = "https://" + base
    todo = []
    for url in clean_list(urls):
        full = url if re.match(r"^https?://", url, re.I) else (base + (url if url.startswith("/") else "/" + url) if base else "")
        if full:
            todo.append((url, full))

    def fetch(item):
        original, full = item
        headers = {"User-Agent": USER_AGENT}
        try:
            response = requests.head(full, allow_redirects=False, timeout=timeout, headers=headers)
            if response.status_code in (403, 405, 501):
                response = requests.get(full, allow_redirects=False, timeout=timeout, headers=headers, stream=True)
                response.close()
            target = response.headers.get("Location", "") if 300 <= response.status_code < 400 else ""
            if target and not re.match(r"^https?://", target, re.I):
                target = requests.compat.urljoin(full, target)
            return original, response.status_code, target
        except requests.RequestException:
            return original, 0, ""

    results: dict[str, tuple] = {}
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(fetch, item) for item in todo]
        for done, future in enumerate(as_completed(futures), start=1):
            row = future.result()
            results[row[0]] = row
            if progress:
                progress(done, len(futures))
    return [results[original] for original, _ in todo if original in results]
