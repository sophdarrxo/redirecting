"""Matching and checking logic for the Redirect Mapper.

Everything here is plain Python and pandas, with no Streamlit imports, so it
can be unit tested and reused outside the app.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Iterable, Optional
from urllib.parse import unquote, urlsplit

import pandas as pd
from rapidfuzz import fuzz, process

# ---------------------------------------------------------------------------
# URL helpers
# ---------------------------------------------------------------------------

PAGE_EXTENSIONS = re.compile(r"\.(html?|php|aspx?|jsp|cfm)$", re.I)
IMAGE_EXTENSIONS = ("jpg", "jpeg", "png", "gif", "webp", "avif", "svg", "jfif", "bmp", "tif", "tiff")
SPREADSHEET_ERRORS = {"#VALUE!", "#N/A", "#REF!", "#NAME?", "#DIV/0!", "#ERROR!", "#NULL!", "#NUM!"}

# Shopify will not create or honour redirects from these path prefixes.
SHOPIFY_RESERVED_PREFIXES = ("/apps", "/application", "/cart", "/carts", "/orders", "/shop", "/services")

# Destinations that exist on every store, so they never need to be in the staging list.
ALWAYS_PRESENT = {"/", "/cart", "/search", "/account", "/account/login", "/account/register", "/collections", "/collections/all"}


def clean_list(values: Iterable) -> list[str]:
    """Strip, drop blanks, and de-duplicate while keeping the original order."""
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if not text or text.lower() == "nan" or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def host_of(url: str) -> str:
    """Hostname of a URL without a leading www., or '' for a bare path."""
    text = str(url).strip()
    if text.startswith("//"):
        text = "https:" + text
    if not re.match(r"^https?://", text, re.I):
        return ""
    return re.sub(r"^www\.", "", urlsplit(text).netloc.lower())


def to_path(url: str, keep_query: bool = True) -> str:
    """Turn a full URL or a bare path into a path that starts with '/'."""
    text = str(url).strip()
    if text.startswith("//"):
        text = "https:" + text
    if re.match(r"^https?://", text, re.I):
        parts = urlsplit(text)
        path = parts.path or "/"
        if keep_query and parts.query:
            path += "?" + parts.query
        return path
    text = text.split("#")[0]
    if not keep_query:
        text = text.split("?")[0]
    if not text.startswith("/"):
        text = "/" + text
    return text


def strip_query(path: str) -> str:
    return path.split("?")[0].split("#")[0]


# ---------------------------------------------------------------------------
# Page types
# ---------------------------------------------------------------------------

# (type, pattern). First match wins. Covers Shopify, WooCommerce, Ashop,
# BigCommerce-style and generic folder names.
TYPE_RULES = [
    ("Home", re.compile(r"^/?$")),
    ("Product", re.compile(r"^/(products?|p|item|items|shop/product)/", re.I)),
    ("Collection", re.compile(r"^/(collections?|c|category|categories|product-category|product-categories|range|ranges)/", re.I)),
    ("Brand", re.compile(r"^/(b|brands?|vendors?|manufacturers?)/", re.I)),
    ("Blog", re.compile(r"^/(blogs?|news|articles?|posts?|journal)(/|$)", re.I)),
    ("Policy", re.compile(r"^/policies/", re.I)),
    ("Page", re.compile(r"^/(pages?|g|info|content)/", re.I)),
    ("System", re.compile(r"^/(cart|basket|checkout|account|member|login|signin|sign-in|register|search|listing|wishlist|my-account)(/|$)", re.I)),
]

# Types that can stand in for each other when matching. A brand page on the old
# site usually becomes a collection on Shopify; a policy usually started as a page.
FAMILY = {
    "Product": "product",
    "Collection": "listing",
    "Brand": "listing",
    "Blog": "blog",
    "Page": "page",
    "Policy": "page",
    "System": "system",
    "Home": "home",
    "Other": "other",
}


def classify(path: str) -> str:
    """Best guess at what kind of page a path is."""
    bare = strip_query(path)
    for name, pattern in TYPE_RULES:
        if pattern.search(bare):
            return name
    return "Other"


# ---------------------------------------------------------------------------
# Slug keys
# ---------------------------------------------------------------------------

def slug_of(path: str) -> str:
    """The meaningful last segment of a path, without a page extension."""
    segments = [s for s in strip_query(path).split("/") if s]
    if not segments:
        return ""
    return PAGE_EXTENSIONS.sub("", segments[-1])


def normalise(slug: str, ignore_from: Iterable[str] = ()) -> str:
    """Lowercase, hyphenated key. '&' becomes 'and'; punctuation is dropped.

    ``ignore_from`` lists words after which the rest of the slug is ignored,
    for example 'preorder' turns 'wingspan-preorder---eta-dec' into 'wingspan'.
    """
    text = unquote(str(slug)).lower()
    text = text.replace("&", " and ").replace("+", " ")
    text = re.sub(r"['’`]", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    for word in ignore_from:
        word = re.sub(r"[^a-z0-9]+", "-", str(word).lower()).strip("-")
        if word:
            text = re.sub(r"(^|-)" + re.escape(word) + r"(-.*)?$", "", text).strip("-")
    return text


def loose_key(key: str) -> str:
    """A forgiving key: drops 'and' and all hyphens.

    Catches 'fame-fable' vs 'fame-and-fable', 'casenight' vs 'case-night',
    and '40000' vs '40-000'.
    """
    return "".join(token for token in key.split("-") if token and token != "and")


# ---------------------------------------------------------------------------
# Page matching
# ---------------------------------------------------------------------------

MATCH_EXACT = "Exact"
MATCH_CLOSE = "Close"
MATCH_CROSS = "Different page type"
MATCH_FUZZY = "Fuzzy"
MATCH_SAME = "Same URL"
MATCH_HOME = "Home page"
MATCH_NONE = "Missing"

REVIEW_MATCHES = {MATCH_CROSS, MATCH_FUZZY}


def _prepare(urls: Iterable[str], ignore_from: Iterable[str]) -> pd.DataFrame:
    rows = []
    for url in clean_list(urls):
        path = to_path(url)
        kind = classify(path)
        key = normalise(slug_of(path), ignore_from)
        rows.append(
            {
                "url": url,
                "path": path,
                "type": kind,
                "family": FAMILY[kind],
                "key": key,
                "loose": loose_key(key),
            }
        )
    return pd.DataFrame(rows, columns=["url", "path", "type", "family", "key", "loose"])


def match_pages(
    live_urls: Iterable[str],
    staging_urls: Iterable[str],
    ignore_from: Iterable[str] = ("preorder", "pre-order"),
    fuzzy_threshold: int = 90,
    use_fuzzy: bool = True,
) -> dict[str, pd.DataFrame]:
    """Match every live URL to its closest staging URL.

    Returns three tables:
    - ``matches``: one row per live URL with the staging match (or none)
    - ``missing``: live URLs with no staging match
    - ``orphans``: staging URLs that no live URL points to
    """
    ignore_from = tuple(ignore_from)
    live = _prepare(live_urls, ignore_from)
    # Staging slugs are never trimmed: 'preorder' there is part of the real handle.
    staging = _prepare(staging_urls, ())

    by_family_key: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_family_loose: dict[tuple[str, str], list[int]] = defaultdict(list)
    by_key: dict[str, list[int]] = defaultdict(list)
    by_loose: dict[str, list[int]] = defaultdict(list)
    by_path: dict[str, int] = {}
    for i, row in enumerate(staging.itertuples(index=False)):
        by_path.setdefault(strip_query(row.path).lower().rstrip("/") or "/", i)
        if not row.key:
            continue
        by_family_key[(row.family, row.key)].append(i)
        by_family_loose[(row.family, row.loose)].append(i)
        by_key[row.key].append(i)
        by_loose[row.loose].append(i)

    results: list[dict] = []
    pending: list[int] = []

    def record(row, staging_index: Optional[int], match: str, score: int, note: str = "") -> None:
        target = staging.iloc[staging_index] if staging_index is not None else None
        results.append(
            {
                "Live URL": row.url,
                "Redirect from": row.path,
                "Redirect to": target["path"] if target is not None else "",
                "Staging URL": target["url"] if target is not None else "",
                "Page type": row.type,
                "Match": match,
                "Confidence": score,
                "Note": note,
            }
        )

    for n, row in enumerate(live.itertuples(index=False)):
        bare = strip_query(row.path).lower().rstrip("/") or "/"
        if row.family == "home":
            results.append(
                {
                    "Live URL": row.url,
                    "Redirect from": row.path,
                    "Redirect to": "/",
                    "Staging URL": "",
                    "Page type": row.type,
                    "Match": MATCH_HOME,
                    "Confidence": 100,
                    "Note": "No redirect needed",
                }
            )
            continue
        if bare in by_path:
            record(row, by_path[bare], MATCH_SAME, 100, "Same path on both sites, no redirect needed")
            continue
        if not row.key:
            results.append(None)  # placeholder, filled below
            pending.append(n)
            continue
        hit = by_family_key.get((row.family, row.key))
        if hit:
            record(row, hit[0], MATCH_EXACT, 100, _many(hit))
            continue
        hit = by_family_loose.get((row.family, row.loose))
        if hit:
            record(row, hit[0], MATCH_CLOSE, 95, "Differs only by 'and' or hyphens. " + _many(hit))
            continue
        hit = by_key.get(row.key)
        if hit:
            kind = staging.iloc[hit[0]]["type"]
            record(row, hit[0], MATCH_CROSS, 85, f"Same name, but staging page is a {kind.lower()}. " + _many(hit))
            continue
        hit = by_loose.get(row.loose)
        if hit:
            kind = staging.iloc[hit[0]]["type"]
            record(row, hit[0], MATCH_CROSS, 80, f"Close name, but staging page is a {kind.lower()}. " + _many(hit))
            continue
        results.append(None)
        pending.append(n)

    # Fuzzy pass for whatever is left, and a "closest" suggestion for the rest.
    closest: dict[int, tuple[str, int]] = {}
    if pending and len(staging):
        choices_by_family: dict[str, tuple[list[str], list[int]]] = {}
        for family, group in staging[staging["loose"] != ""].groupby("family"):
            choices_by_family[family] = (group["loose"].tolist(), group.index.tolist())
        all_choices = (staging["loose"].tolist(), list(range(len(staging))))
        for n in pending:
            row = live.iloc[n]
            if not row["loose"] or not use_fuzzy:
                continue
            keys, indexes = choices_by_family.get(row["family"], all_choices)
            if not keys:
                keys, indexes = all_choices
            best = process.extractOne(row["loose"], keys, scorer=fuzz.ratio, score_cutoff=50)
            if best:
                _, score, position = best
                closest[n] = (indexes[position], int(round(score)))

    for n in pending:
        row = live.iloc[n]
        slot = n  # every live row adds exactly one entry, so positions line up
        best = closest.get(n)
        if best and best[1] >= fuzzy_threshold:
            target = staging.iloc[best[0]]
            results[slot] = {
                "Live URL": row["url"],
                "Redirect from": row["path"],
                "Redirect to": target["path"],
                "Staging URL": target["url"],
                "Page type": row["type"],
                "Match": MATCH_FUZZY,
                "Confidence": best[1],
                "Note": "Similar name, check before using",
            }
        else:
            note = ""
            if best:
                note = f"Closest on staging: {staging.iloc[best[0]]['path']} ({best[1]}% similar)"
            results[slot] = {
                "Live URL": row["url"],
                "Redirect from": row["path"],
                "Redirect to": "",
                "Staging URL": "",
                "Page type": row["type"],
                "Match": MATCH_NONE,
                "Confidence": 0,
                "Note": note,
            }

    columns = ["Live URL", "Redirect from", "Redirect to", "Staging URL", "Page type", "Match", "Confidence", "Note"]
    matches = pd.DataFrame([r for r in results if r is not None], columns=columns)

    missing = matches[matches["Match"] == MATCH_NONE][["Live URL", "Redirect from", "Page type", "Note"]].rename(
        columns={"Redirect from": "Live path", "Note": "Closest staging page"}
    )
    missing = missing.reset_index(drop=True)
    missing["Suggested action"] = missing["Page type"].map(_suggest_action)

    used = set(matches.loc[matches["Redirect to"] != "", "Redirect to"])
    orphans = staging[~staging["path"].isin(used)][["url", "path", "type"]].rename(
        columns={"url": "Staging URL", "path": "Staging path", "type": "Page type"}
    )
    return {"matches": matches, "missing": missing, "orphans": orphans.reset_index(drop=True)}


def _many(hits: list[int]) -> str:
    return f"{len(hits)} staging pages share this name, first one used" if len(hits) > 1 else ""


def _suggest_action(page_type: str) -> str:
    return {
        "Product": "Add the product to staging, or redirect to its collection",
        "Collection": "Create the collection on staging, or redirect to the nearest one",
        "Brand": "Create a brand collection on staging, or redirect to a brands page",
        "Blog": "Migrate the article, or redirect to the blog index",
        "Page": "Create the page on staging, or redirect to the closest page",
        "Policy": "Point to the matching store policy",
        "System": "Map by hand (cart, account, and search pages)",
    }.get(page_type, "Review and map by hand")


def redirect_export(matches: pd.DataFrame, include_review: bool = True, new_domain: str = "") -> pd.DataFrame:
    """The two-column import file: 'Redirect from' and 'Redirect to'.

    Rows that need no redirect (home page, identical paths) and rows with no
    match are left out. Sources are de-duplicated without regard to case,
    because Shopify stores redirect paths in lowercase.
    """
    keep = matches[(matches["Redirect to"] != "") & (~matches["Match"].isin([MATCH_HOME, MATCH_SAME]))]
    if not include_review:
        keep = keep[~keep["Match"].isin(REVIEW_MATCHES)]
    out = keep[["Redirect from", "Redirect to"]].copy()
    out = out[out["Redirect from"].str.lower() != out["Redirect to"].str.lower()]
    out = out[~out["Redirect from"].str.lower().duplicated()]
    domain = new_domain.strip().rstrip("/")
    if domain:
        if not re.match(r"^https?://", domain, re.I):
            domain = "https://" + domain
        out["Redirect to"] = domain + out["Redirect to"]
    return out.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Image matching
# ---------------------------------------------------------------------------

DEST_SHOPIFY = "Shopify store path (/cdn/shop/files/<filename>)"
DEST_STAGING = "Staging image URL exactly as supplied"
DEST_CUSTOM = "Custom prefix + filename"
DEST_MODES = [DEST_SHOPIFY, DEST_STAGING, DEST_CUSTOM]

_SIZE_SUFFIX = re.compile(r"_(\d+x\d*|x\d+|pico|icon|thumb|small|compact|medium|large|grande|original|master)(@\dx)?$", re.I)
_UUID_SUFFIX = re.compile(r"_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


def _filename(url: str) -> str:
    return unquote(strip_query(to_path(url)).rstrip("/").split("/")[-1])


def _split_name(filename: str) -> tuple[str, str]:
    if "." in filename:
        stem, ext = filename.rsplit(".", 1)
        if ext.lower() in IMAGE_EXTENSIONS:
            return stem, ext.lower()
    return filename, ""


def _image_stem(filename: str) -> str:
    stem, _ = _split_name(filename)
    stem = _SIZE_SUFFIX.sub("", stem)
    return stem.lower()


def _image_loose(filename: str) -> str:
    stem = _UUID_SUFFIX.sub("", _image_stem(filename))
    return re.sub(r"[^a-z0-9]+", "", stem)


def match_images(
    live_images: Iterable[str],
    staging_images: Iterable[str],
    dest_mode: str = DEST_SHOPIFY,
    custom_prefix: str = "",
    live_domain: str = "",
) -> dict[str, pd.DataFrame]:
    """Match live image URLs to staging image files by filename.

    Returns ``matches`` (every live image), ``missing`` (no file on staging)
    and ``external`` (images hosted on a different domain from the live site,
    which a redirect on the store can never catch).
    """
    live = clean_list(live_images)
    staging = clean_list(staging_images)
    site_host = host_of(live_domain) or re.sub(r"^www\.", "", live_domain.strip().lower().split("/")[0])

    by_name: dict[str, str] = {}
    by_stem: dict[str, str] = {}
    by_loose: dict[str, str] = {}
    for item in staging:
        name = _filename(item)
        if not name:
            continue
        by_name.setdefault(name.lower(), item)
        by_stem.setdefault(_image_stem(name), item)
        loose = _image_loose(name)
        if loose:
            by_loose.setdefault(loose, item)

    def destination(staging_item: str) -> str:
        name = _filename(staging_item)
        if dest_mode == DEST_STAGING:
            return staging_item
        if dest_mode == DEST_CUSTOM:
            prefix = custom_prefix.strip() or "/"
            return prefix.rstrip("/") + "/" + name
        return "/cdn/shop/files/" + name

    rows = []
    for item in live:
        name = _filename(item)
        host = host_of(item)
        external = bool(host and site_host and host != site_host)
        hit, match, note = None, MATCH_NONE, ""
        if name.lower() in by_name:
            hit, match = by_name[name.lower()], MATCH_EXACT
        elif _image_stem(name) in by_stem:
            hit, match = by_stem[_image_stem(name)], "Same name, different extension"
            note = f"Staging file is {_filename(hit)}"
        elif _image_loose(name) and _image_loose(name) in by_loose:
            hit, match = by_loose[_image_loose(name)], MATCH_CLOSE
            note = f"Staging file is {_filename(hit)}, check before using"
        if external:
            note = (note + " " if note else "") + f"Hosted on {host}, so a redirect on the store cannot catch it."
        rows.append(
            {
                "Live image": item,
                "Redirect from": to_path(item, keep_query=False),
                "Redirect to": destination(hit) if hit else "",
                "Staging file": _filename(hit) if hit else "",
                "Match": match,
                "On another domain": "Yes" if external else "No",
                "Note": note.strip(),
            }
        )

    columns = ["Live image", "Redirect from", "Redirect to", "Staging file", "Match", "On another domain", "Note"]
    matches = pd.DataFrame(rows, columns=columns)
    missing = matches[matches["Match"] == MATCH_NONE][["Live image", "Redirect from"]].rename(
        columns={"Redirect from": "Live path"}
    )
    missing = missing.reset_index(drop=True)
    missing["Suggested action"] = "Upload the image to staging under the same filename, or leave it out"
    external = matches[matches["On another domain"] == "Yes"][["Live image", "Match", "Note"]].reset_index(drop=True)
    return {"matches": matches, "missing": missing, "external": external}


def image_export(matches: pd.DataFrame) -> pd.DataFrame:
    """Two-column import file for the images that can actually be redirected."""
    keep = matches[(matches["Redirect to"] != "") & (matches["On another domain"] == "No")]
    out = keep[["Redirect from", "Redirect to"]].copy()
    out = out[~out["Redirect from"].str.lower().duplicated()]
    return out.reset_index(drop=True)


# ---------------------------------------------------------------------------
# Checking an existing redirect map
# ---------------------------------------------------------------------------

def audit_map(
    redirect_map: pd.DataFrame,
    live_urls: Iterable[str] = (),
    staging_urls: Iterable[str] = (),
    shopify_rules: bool = True,
) -> dict[str, pd.DataFrame]:
    """Check a from/to redirect map before it is uploaded.

    ``redirect_map`` needs its source in the first column and its destination
    in the second. Returns ``issues`` (one row per problem), ``not_in_map``
    (live URLs with no row) and ``clean`` (rows that passed every blocking
    check, ready to import).
    """
    frame = redirect_map.iloc[:, :2].copy()
    frame.columns = ["from", "to"]
    frame = frame.fillna("").astype(str).apply(lambda col: col.str.strip())
    frame["row"] = range(2, len(frame) + 2)  # spreadsheet row, counting the header
    frame = frame[(frame["from"] != "") | (frame["to"] != "")]

    staging_paths = {strip_query(to_path(u)).lower().rstrip("/") or "/" for u in clean_list(staging_urls)}
    live_list = clean_list(live_urls)
    live_paths = {to_path(u).lower() for u in live_list}
    have_staging, have_live = bool(staging_paths), bool(live_paths)

    lower_from = frame["from"].str.lower()
    first_seen: dict[str, int] = {}
    sources = set(lower_from)
    # Rows that really move somewhere. A row that redirects to itself is not a chain link.
    moving_sources = set(
        frame.loc[lower_from.str.rstrip("/") != frame["to"].str.lower().str.rstrip("/"), "from"].str.lower()
    )
    issues: list[dict] = []
    blocked: set[int] = set()

    def add(row, issue: str, detail: str, blocking: bool) -> None:
        issues.append(
            {
                "Row": row.row,
                "Redirect from": row["from"],
                "Redirect to": row.to,
                "Issue": issue,
                "Detail": detail,
                "Blocks import": "Yes" if blocking else "No",
            }
        )
        if blocking:
            blocked.add(row.row)

    for row in frame.itertuples(index=False):
        row = _RowView(row)
        source, target = row["from"], row.to
        if not source or not target:
            add(row, "Blank cell", "Both columns need a value.", True)
            continue
        if source in SPREADSHEET_ERRORS or target in SPREADSHEET_ERRORS:
            add(row, "Spreadsheet error", "A formula returned an error instead of a URL. The lookup usually found nothing.", True)
            continue
        if re.match(r"^https?://", source, re.I):
            add(row, "Source is a full URL", "Use the path only, starting with '/'.", True)
        elif not source.startswith("/"):
            add(row, "Source has no leading slash", "Paths need to start with '/'.", True)
        if " " in source or " " in target:
            add(row, "Contains a space", "Spaces usually mean a broken URL.", False)
        key = source.lower()
        if key in first_seen:
            add(row, "Duplicate source", f"Same path as row {first_seen[key]} (case is ignored).", True)
        else:
            first_seen[key] = row.row
        if source.lower().rstrip("/") == target.lower().rstrip("/"):
            add(row, "Redirects to itself", "Source and destination are the same.", True)
        target_path = to_path(target) if not re.match(r"^https?://", target, re.I) else ""
        if target_path and target_path.lower() in moving_sources and target_path.lower() != key:
            add(row, "Redirect chain", "The destination is itself redirected by another row. Point straight to the final page.", False)
        if shopify_rules:
            if source.lower().startswith(SHOPIFY_RESERVED_PREFIXES) and re.match(
                r"^/(apps|application|carts?|orders|shop|services)(/|$)", source, re.I
            ):
                add(row, "Reserved Shopify path", "Shopify will not redirect paths under this prefix.", False)
            if target.lower().startswith("/s/files/"):
                add(row, "Image path will 404", "'/s/files/…' does not load on the store's own domain. Use '/cdn/shop/files/<filename>'.", True)
        if have_staging and target_path:
            bare = strip_query(target_path).lower().rstrip("/") or "/"
            if bare not in staging_paths and bare not in ALWAYS_PRESENT and not bare.startswith(("/cdn/", "/policies/")):
                add(row, "Destination not on staging", "No staging URL matches this destination, so the redirect would land on a 404.", True)
        if have_live and source.startswith("/") and source.lower() not in live_paths:
            add(row, "Source not on live site", "Not in the live URL list. Harmless if it is an older URL you still want covered.", False)

    issue_columns = ["Row", "Redirect from", "Redirect to", "Issue", "Detail", "Blocks import"]
    issues_frame = pd.DataFrame(issues, columns=issue_columns)

    not_in_map = pd.DataFrame(
        [
            {"Live URL": url, "Live path": to_path(url), "Page type": classify(to_path(url))}
            for url in live_list
            if to_path(url).lower() not in sources and classify(to_path(url)) != "Home"
        ],
        columns=["Live URL", "Live path", "Page type"],
    )

    clean = frame[~frame["row"].isin(blocked)][["from", "to"]].rename(
        columns={"from": "Redirect from", "to": "Redirect to"}
    )
    return {"issues": issues_frame, "not_in_map": not_in_map, "clean": clean.reset_index(drop=True)}


class _RowView:
    """Lets a namedtuple row with a 'from' column (a Python keyword) be read."""

    def __init__(self, row) -> None:
        self._row = row
        self.to = row[1]
        self.row = row[2]

    def __getitem__(self, name: str):
        return self._row[0] if name == "from" else getattr(self._row, name)


# ---------------------------------------------------------------------------
# Existing 301s and 404s on the live site
# ---------------------------------------------------------------------------

ACTION_UPDATE = "Update: point to the new URL"
ACTION_KEEP = "Keep: same destination exists on the new site"
ACTION_EXTERNAL = "Keep: goes to another site"
ACTION_REVIEW = "Review: similar page found"
ACTION_DECIDE = "Decide: destination has no page on the new site"
ACTION_BROKEN = "Fix: currently lands on an error page"
ACTION_LOOP = "Fix: redirect loop"
ACTION_HOME = "Check: redirects to the home page"
ACTION_SAME_PAGE = "Keep: same page (http, www, or trailing-slash redirect)"

NOT_FOUND_REDIRECT = "Redirect: an equivalent page exists"
NOT_FOUND_LEAVE = "Leave as a 404, or redirect if it has links or traffic"

_GOOD_MATCHES = {MATCH_EXACT, MATCH_CLOSE, MATCH_SAME, MATCH_HOME}
STATUS_COLUMNS = ["URL", "Path", "Status", "Target"]


def to_status(value) -> int:
    """'301', 301.0 and '301 Moved Permanently' all become 301. Unknown is 0."""
    found = re.search(r"\d{3}", str(value))
    return int(found.group(0)) if found else 0


def status_table(rows: Iterable) -> pd.DataFrame:
    """Build the status table from (url, status, redirect target) rows.

    The first row seen for a path wins, so put the most trusted source first.
    """
    seen: set[str] = set()
    out = []
    for url, status, target in rows:
        url = str(url).strip()
        if not url or url.lower() == "nan":
            continue
        path = to_path(url)
        if path.lower() in seen:
            continue
        seen.add(path.lower())
        target = "" if target is None or str(target).strip().lower() == "nan" else str(target).strip()
        out.append({"URL": url, "Path": path, "Status": to_status(status), "Target": target})
    return pd.DataFrame(out, columns=STATUS_COLUMNS)


def review_existing(
    status: pd.DataFrame,
    staging_urls: Iterable[str],
    live_domain: str = "",
    ignore_from: Iterable[str] = ("preorder", "pre-order"),
    fuzzy_threshold: int = 90,
    use_fuzzy: bool = True,
) -> dict[str, pd.DataFrame]:
    """Work out what to do with redirects and 404s that already exist on the live site.

    An existing redirect points at a live URL, which is about to move. Each one
    is followed to the end of its chain and then pointed at that page's new
    home on staging. Returns ``redirects``, ``not_found`` and ``other``.
    """
    by_path = {row.Path.lower(): row for row in status.itertuples(index=False)}
    site_host = host_of(live_domain) or re.sub(r"^www\.", "", live_domain.strip().lower().split("/")[0])
    if not site_host:
        hosts = [h for h in (host_of(u) for u in status["URL"].head(2000)) if h]
        site_host = max(set(hosts), key=hosts.count) if hosts else ""

    def resolve(target: str, source_url: str) -> tuple[str, bool]:
        """(destination, is_external). Internal destinations come back as paths."""
        if not target:
            return "", False
        host = host_of(target)
        home = host_of(source_url) or site_host
        if host and home and host != home:
            return target, True
        return to_path(target), False

    followed = []
    same_page: list = []
    for row in status[(status["Status"] >= 300) & (status["Status"] < 400)].itertuples(index=False):
        first, first_external = resolve(row.Target, row.URL)
        if first and not first_external and first.lower().rstrip("/") == row.Path.lower().rstrip("/"):
            # http to https, non-www to www, or a trailing slash: the page itself has not moved.
            same_page.append(row)
            continue
        visited = {row.Path.lower()}
        target, hops, final, external, loop = row.Target, 0, "", False, False
        while True:
            destination, is_external = resolve(target, row.URL)
            if not destination:
                break
            hops += 1
            final = destination
            if is_external:
                external = True
                break
            if destination.lower() in visited:
                loop = True
                break
            visited.add(destination.lower())
            following = by_path.get(destination.lower())
            if following is not None and 300 <= following.Status < 400 and following.Target and hops < 10:
                target = following.Target
                continue
            break
        final_row = by_path.get(final.lower()) if final and not external else None
        followed.append((row, hops, final, external, loop, final_row.Status if final_row is not None else None))

    missing_rows = status[status["Status"].isin([404, 410])]
    to_match = [f[2] for f in followed if f[2] and not f[3]] + [f[0].Path for f in followed] + list(missing_rows["Path"])
    found: dict[str, tuple[str, str, int, str]] = {}
    if to_match:
        matched = match_pages(to_match, staging_urls, ignore_from=ignore_from, fuzzy_threshold=fuzzy_threshold, use_fuzzy=use_fuzzy)["matches"]
        for item in matched.itertuples(index=False):
            found[item[1]] = (item[2], item[5], item[6], item[7])  # to, match, confidence, note

    def lookup(path: str) -> tuple[str, str, str]:
        to, match, _, note = found.get(path, ("", MATCH_NONE, 0, ""))
        return (to, match, note) if to else ("", MATCH_NONE, note)

    redirect_rows = []
    for row, hops, final, external, loop, final_status in followed:
        notes = []
        new, action = "", ACTION_DECIDE
        if loop:
            action = ACTION_LOOP
            notes.append("The redirect leads back to a URL it has already passed through.")
        elif external:
            new, action = final, ACTION_EXTERNAL
        elif not final:
            notes.append("No redirect target was recorded for this URL.")
        elif final_status is not None and final_status >= 400:
            to, match, _ = lookup(row.Path)
            if match in _GOOD_MATCHES:
                new, action = to, ACTION_BROKEN
                notes.append(f"Lands on a {final_status} today. An equivalent page exists on the new site.")
            elif match in REVIEW_MATCHES:
                new, action = to, ACTION_REVIEW
                notes.append(f"Lands on a {final_status} today. A similar page exists, check before using.")
            else:
                action = ACTION_BROKEN
                notes.append(f"Lands on a {final_status} today and nothing similar exists. Choose a destination or drop the redirect.")
        elif (strip_query(final).rstrip("/") == "") and strip_query(row.Path).rstrip("/") != "":
            to, match, _ = lookup(row.Path)
            action = ACTION_HOME
            if match in _GOOD_MATCHES and to != "/":
                new = to
                notes.append("Often a removed page. An equivalent page exists on the new site, suggested instead of the home page.")
            else:
                new = "/"
                notes.append("Often a removed page. Stays on the home page unless you choose somewhere better.")
        else:
            to, match, _ = lookup(final)
            if match in (MATCH_SAME, MATCH_HOME):
                new, action = to, ACTION_KEEP
            elif match in (MATCH_EXACT, MATCH_CLOSE):
                new, action = to, ACTION_UPDATE
            elif match in REVIEW_MATCHES:
                new, action = to, ACTION_REVIEW
                notes.append("Destination matched by a similar name, check before using.")
            else:
                notes.append("The page it points to has no equivalent on staging.")
        if hops > 1:
            notes.append(f"Chain of {hops} hops, pointed straight to the end.")
        if row.Status in (302, 303, 307):
            notes.append(f"Temporary redirect ({row.Status}) on the live site.")
        settled = action in (ACTION_KEEP, ACTION_EXTERNAL) and hops <= 1
        redirect_rows.append(
            {
                "Redirect from": row.Path,
                "Currently goes to": row.Target,
                "Final live destination": final,
                "Hops": hops,
                "Live status": row.Status,
                "New destination": new,
                "Action": action,
                "Needs adjusting": "No" if settled else "Yes",
                "Note": " ".join(notes),
            }
        )
    for row in same_page:
        redirect_rows.append(
            {
                "Redirect from": row.Path,
                "Currently goes to": row.Target,
                "Final live destination": row.Path,
                "Hops": 1,
                "Live status": row.Status,
                "New destination": "",
                "Action": ACTION_SAME_PAGE,
                "Needs adjusting": "No",
                "Note": "The new platform handles this on its own. Match the page itself in the Page redirects tab.",
            }
        )
    redirect_columns = ["Redirect from", "New destination", "Action", "Needs adjusting", "Currently goes to", "Final live destination", "Hops", "Live status", "Note"]
    redirects = pd.DataFrame(redirect_rows, columns=redirect_columns)

    pointed_at = {f[2].lower() for f in followed if f[2] and not f[3]}
    not_found_rows = []
    for row in missing_rows.itertuples(index=False):
        to, match, note = lookup(row.Path)
        if match in _GOOD_MATCHES:
            action = NOT_FOUND_REDIRECT
        elif match in REVIEW_MATCHES:
            action = ACTION_REVIEW
        else:
            action = NOT_FOUND_LEAVE
        not_found_rows.append(
            {
                "URL": row.URL,
                "Path": row.Path,
                "Live status": row.Status,
                "Suggested destination": to,
                "Match": match,
                "Action": action,
                "Existing redirects point here": "Yes" if row.Path.lower() in pointed_at else "No",
                "Note": note,
            }
        )
    not_found = pd.DataFrame(
        not_found_rows,
        columns=["URL", "Path", "Live status", "Suggested destination", "Match", "Action", "Existing redirects point here", "Note"],
    )

    other = status[((status["Status"] >= 400) & ~status["Status"].isin([404, 410])) | (status["Status"] == 0)][["URL", "Status"]].copy()
    other["Note"] = other["Status"].map(
        lambda code: "Could not be reached or no status recorded" if code == 0 else ("Server error" if code >= 500 else "Blocked, forbidden, or another client error")
    )
    return {"redirects": redirects, "not_found": not_found, "other": other.reset_index(drop=True)}


def existing_export(redirects: pd.DataFrame, not_found: pd.DataFrame, include_review: bool = False) -> pd.DataFrame:
    """Import rows for existing redirects with a new destination, plus recoverable 404s."""
    keep = redirects[(redirects["New destination"] != "") & (redirects["Action"] != ACTION_LOOP)]
    recover = not_found[not_found["Suggested destination"] != ""]
    if not include_review:
        keep = keep[keep["Action"] != ACTION_REVIEW]
        recover = recover[recover["Action"] != ACTION_REVIEW]
    out = pd.concat(
        [
            keep[["Redirect from", "New destination"]].rename(columns={"New destination": "Redirect to"}),
            recover[["Path", "Suggested destination"]].rename(columns={"Path": "Redirect from", "Suggested destination": "Redirect to"}),
        ],
        ignore_index=True,
    )
    out = out[out["Redirect from"].str.lower() != out["Redirect to"].str.lower()]
    out = out[~out["Redirect from"].str.lower().duplicated()]
    return out.reset_index(drop=True)
