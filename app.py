"""Redirect Mapper: match live URLs to staging, find what is missing, export CSVs.

Run locally with:  streamlit run app.py
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pandas as pd
import streamlit as st

from redirect_tool import core, inputs, ui

SAMPLES = Path(__file__).parent / "sample_data"

st.set_page_config(page_title="Redirect Mapper | Q Agency", page_icon="🔀", layout="wide")
ui.inject_style()
ui.header(
    "Redirect Mapper",
    "Match live URLs to staging, catch what is missing, and export import-ready redirects.",
)


# ---------------------------------------------------------------------------
# Cached work
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False)
def load_file(name: str, data: bytes):
    return inputs.read_upload(name, data)


@st.cache_data(show_spinner="Matching pages…")
def run_pages(live: tuple, staging: tuple, ignore: tuple, threshold: int, use_fuzzy: bool):
    return core.match_pages(live, staging, ignore_from=ignore, fuzzy_threshold=threshold, use_fuzzy=use_fuzzy)


@st.cache_data(show_spinner="Matching images…")
def run_images(live: tuple, staging: tuple, mode: str, prefix: str, domain: str):
    return core.match_images(live, staging, dest_mode=mode, custom_prefix=prefix, live_domain=domain)


@st.cache_data(show_spinner="Checking the map…")
def run_audit(frame: pd.DataFrame, live: tuple, staging: tuple, shopify: bool):
    return core.audit_map(frame, live, staging, shopify_rules=shopify)


@st.cache_data(show_spinner=False)
def sample_column(file_name: str) -> list[str]:
    path = SAMPLES / file_name
    if not path.exists():
        return []
    return core.clean_list(pd.read_csv(path, dtype=str, keep_default_na=False).iloc[:, 0])


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    ui.heading("Project")
    project = st.text_input("Client or project name", placeholder="e.g. Acme Store", help="Used in the names of the files you download.")
    use_sample = st.toggle("Load sample data", value=False, help="Fills every tab with a small made-up store so you can see how the tool works.")

    ui.heading("Matching")
    ignore_text = st.text_input(
        "Ignore the rest of a live URL after",
        value="preorder, pre-order",
        help="Comma-separated words. 'wingspan-preorder-eta-dec' is matched as 'wingspan'. Leave blank to switch off.",
    )
    ignore_from = tuple(word.strip() for word in ignore_text.split(",") if word.strip())
    use_fuzzy = st.toggle("Suggest similar names", value=True, help="Looks for near-miss names when nothing matches exactly. These are always flagged for review.")
    threshold = st.slider("How similar a name must be", 70, 100, 90, disabled=not use_fuzzy, help="Higher is stricter. 90 catches small spelling differences without many false matches.")

    ui.heading("Export")
    include_review = st.toggle("Include rows that need review", value=False, help="Adds fuzzy and different-page-type matches to the import file. Check them first.")
    new_domain = st.text_input("Add a domain to destinations", placeholder="Leave blank for Shopify", help="Shopify wants relative paths, so leave this blank. Other platforms may need the full new URL.")

    st.divider()
    st.caption("Nothing you upload is stored. It lives in this browser session only and is gone when you close the tab.")


# ---------------------------------------------------------------------------
# Input helper
# ---------------------------------------------------------------------------

def url_source(key: str, noun: str, value_kinds: list[str], sample_file: str = "", allow_sitemap: bool = True, prefer: tuple = ()) -> list[str]:
    """Upload, paste, or fetch a list of URLs. Returns a clean, de-duplicated list."""
    urls: list[str] = []
    files = st.file_uploader(
        f"Upload {noun}",
        type=["csv", "tsv", "txt", "xml", "xlsx"],
        accept_multiple_files=True,
        key=f"{key}_files",
        help="CSV or Excel exports (Screaming Frog, Shopify, a spreadsheet), a sitemap XML file, or a text file with one URL per line. Add as many files as you need.",
    )
    for file in files or []:
        try:
            kind, payload = load_file(file.name, file.getvalue())
        except Exception as error:  # a broken or unsupported file should not stop the app
            st.error(f"Could not read {file.name}: {error}")
            continue
        if kind == "list":
            urls += payload
            st.caption(f"{file.name}: {len(payload):,} URLs")
            continue
        columns = list(payload.columns)
        guessed = inputs.guess_column(payload, prefer)
        left, right = st.columns(2)
        column = left.selectbox(f"Column in {file.name}", columns, index=columns.index(guessed), key=f"{key}_col_{file.name}")
        value_kind = value_kinds[0]
        if len(value_kinds) > 1:
            value_kind = right.selectbox("These values are", value_kinds, key=f"{key}_kind_{file.name}")
        urls += inputs.values_to_urls(payload[column], value_kind)

    with st.expander("Paste a list instead"):
        pasted = st.text_area("One per line", key=f"{key}_paste", height=130, label_visibility="collapsed", placeholder="One per line")
        urls += inputs.parse_text(pasted)

    if allow_sitemap:
        with st.expander("Fetch from a sitemap"):
            left, right = st.columns([4, 1], vertical_alignment="bottom")
            address = left.text_input("Sitemap or site address", key=f"{key}_sitemap_url", placeholder="https://www.example.com.au/sitemap.xml")
            if right.button("Fetch", key=f"{key}_sitemap_go", width="stretch") and address:
                try:
                    with st.spinner("Reading the sitemap…"):
                        st.session_state[f"{key}_sitemap"] = inputs.fetch_sitemap(address)
                except ValueError as error:
                    st.session_state[f"{key}_sitemap"] = []
                    st.error(str(error))
            fetched = st.session_state.get(f"{key}_sitemap", [])
            if fetched:
                st.caption(f"{len(fetched):,} URLs fetched from the sitemap.")
                if st.button("Remove fetched URLs", key=f"{key}_sitemap_clear"):
                    st.session_state[f"{key}_sitemap"] = []
                    st.rerun()
            urls += fetched

    if use_sample and sample_file:
        urls += sample_column(sample_file)

    urls = core.clean_list(urls)
    ui.pill(len(urls), noun + " loaded")
    return urls


def most_common_host(urls: list[str]) -> str:
    hosts = Counter(host for host in (core.host_of(u) for u in urls[:2000]) if host)
    return hosts.most_common(1)[0][0] if hosts else ""


tab_pages, tab_images, tab_missing, tab_audit, tab_help = st.tabs(
    ["Page redirects", "Image redirects", "Missing pages", "Check a redirect map", "How to use"]
)

# ---------------------------------------------------------------------------
# Tab 1: page redirects
# ---------------------------------------------------------------------------

with tab_pages:
    left, right = st.columns(2, gap="large")
    with left:
        ui.heading("Live site URLs", "Every URL on the current site: a crawl export, a sitemap, or a pasted list.")
        live_urls = url_source("live", "live URLs", [inputs.AS_URL], "live_urls.csv", prefer=("address", "url"))
    with right:
        ui.heading("Staging site URLs", "Every page on the new site. For Shopify, product and collection exports with a Handle column work too.")
        staging_urls = url_source("staging", "staging URLs", inputs.PAGE_VALUE_KINDS, "staging_urls.csv", prefer=("url", "address", "handle"))

    page_result = None
    if live_urls and staging_urls:
        page_result = run_pages(tuple(live_urls), tuple(staging_urls), ignore_from, threshold, use_fuzzy)
        matches, missing, orphans = page_result["matches"], page_result["missing"], page_result["orphans"]
        review = matches[matches["Match"].isin(core.REVIEW_MATCHES)]
        no_redirect = matches["Match"].isin([core.MATCH_HOME, core.MATCH_SAME])
        confident = matches[(matches["Redirect to"] != "") & ~matches["Match"].isin(core.REVIEW_MATCHES) & ~no_redirect]
        export = core.redirect_export(matches, include_review=include_review, new_domain=new_domain)

        st.divider()
        ui.cards(
            [
                ("Live URLs", len(matches), "Checked against staging"),
                ("Matched", len(confident), "Confident, ready to import"),
                ("Need review", len(review), "Similar name or different page type"),
                ("Missing from staging", len(missing), "No page to redirect to"),
                ("Staging pages with no redirect", len(orphans), "New pages, or live pages you have not listed", True),
            ]
        )
        if len(missing):
            ui.note(f"<b>{len(missing):,} live URLs have nowhere to go on staging.</b> They are listed in the Missing pages tab, ready to export for the team.")

        view_map, view_review, view_orphans = st.tabs(["Redirect map", f"Needs review ({len(review):,})", f"On staging with no redirect ({len(orphans):,})"])
        with view_map:
            a, b, c = st.columns([2, 2, 3])
            match_filter = a.multiselect("Match", sorted(matches["Match"].unique()), placeholder="All match types", key="pages_match_filter")
            type_filter = b.multiselect("Page type", sorted(matches["Page type"].unique()), placeholder="All page types", key="pages_type_filter")
            search = c.text_input("Search", placeholder="Part of a URL", key="pages_search")
            shown = matches
            if match_filter:
                shown = shown[shown["Match"].isin(match_filter)]
            if type_filter:
                shown = shown[shown["Page type"].isin(type_filter)]
            if search:
                needle = search.lower()
                shown = shown[shown["Redirect from"].str.lower().str.contains(needle, regex=False) | shown["Redirect to"].str.lower().str.contains(needle, regex=False)]
            ui.table(shown.drop(columns=["Live URL", "Staging URL"]), "pages_table")
            st.caption(f"Showing {len(shown):,} of {len(matches):,} live URLs.")
            d1, d2, _ = st.columns([2, 2, 3])
            with d1:
                ui.download(export, f"Download import file ({len(export):,} redirects)", ui.filename(project, "redirect-import"), "dl_import", primary=True)
            with d2:
                ui.download(matches, "Download full match table", ui.filename(project, "redirect-matches"), "dl_matches")
            st.caption("The import file has two columns, 'Redirect from' and 'Redirect to', which is the format Shopify's redirect importer expects. Rows that need no redirect are left out.")
        with view_review:
            ui.heading("Check these before importing", "A similar name is not proof of the same page. Turn on 'Include rows that need review' in the sidebar once you are happy with them.")
            ui.table(review.drop(columns=["Live URL", "Staging URL"]), "review_table")
            ui.download(review, "Download rows to review", ui.filename(project, "redirects-to-review"), "dl_review")
        with view_orphans:
            ui.heading("Staging pages nothing points to", "Usually new pages. Worth a look in case a live page is missing from your live list.")
            ui.table(orphans, "orphans_table")
            ui.download(orphans, "Download staging pages with no redirect", ui.filename(project, "staging-no-redirect"), "dl_orphans")
    else:
        need = [name for name, items in (("live URLs", live_urls), ("staging URLs", staging_urls)) if not items]
        ui.note(f"Add your <b>{' and '.join(need)}</b> above to start matching, or switch on <b>Load sample data</b> in the sidebar.")

# ---------------------------------------------------------------------------
# Tab 2: image redirects
# ---------------------------------------------------------------------------

image_result = None
with tab_images:
    ui.note(
        "Images are matched by <b>filename</b>, separately from pages, because they usually live somewhere else on the new site. "
        "On Shopify, a redirect on your store must point to <b>/cdn/shop/files/&lt;filename&gt;</b>; the '/s/files/…' path does not load on the store's own domain."
    )
    left, right = st.columns(2, gap="large")
    with left:
        ui.heading("Live image URLs", "Image addresses from a crawl of the current site.")
        live_images = url_source("live_img", "live images", [inputs.AS_FILENAME], "live_images.csv", allow_sitemap=False, prefer=("address", "image src", "src", "url"))
    with right:
        ui.heading("Staging image files", "Filenames or URLs of the images on the new site, such as a Shopify Files export.")
        staging_images = url_source("staging_img", "staging images", [inputs.AS_FILENAME], "staging_images.csv", allow_sitemap=False, prefer=("url", "filename", "image src", "src"))

    o1, o2, o3 = st.columns([3, 2, 2])
    dest_mode = o1.selectbox("Where the redirect should point", core.DEST_MODES, key="img_dest_mode")
    custom_prefix = o2.text_input("Custom prefix", placeholder="/media/images", disabled=dest_mode != core.DEST_CUSTOM, key="img_prefix")
    detected_domain = most_common_host(live_urls) or most_common_host(live_images)
    typed_domain = o3.text_input("Live site domain", placeholder=detected_domain or "www.example.com.au", help="Images on any other domain are flagged, because a redirect on your store can never catch them. Leave blank to use the domain found in your live URLs.", key="img_domain")
    live_domain = typed_domain.strip() or detected_domain

    if live_images and staging_images:
        image_result = run_images(tuple(live_images), tuple(staging_images), dest_mode, custom_prefix, live_domain)
        img, img_missing, img_external = image_result["matches"], image_result["missing"], image_result["external"]
        img_export = core.image_export(img)
        st.divider()
        ui.cards(
            [
                ("Live images", len(img), "Checked against staging files"),
                ("Ready to redirect", len(img_export), "File found on staging"),
                ("No file on staging", len(img_missing), "Would redirect to a 404"),
                ("On another domain", len(img_external), "Cannot be redirected", True),
            ]
        )
        if (img["Redirect to"].str.lower().str.startswith("/s/files/")).any():
            st.warning("Some destinations start with '/s/files/'. That path returns a 404 on a Shopify store's own domain. Switch the destination to the Shopify store path.")
        v1, v2, v3 = st.tabs(["Image redirect map", f"No file on staging ({len(img_missing):,})", f"On another domain ({len(img_external):,})"])
        with v1:
            ui.table(img.drop(columns=["Live image"]), "img_table")
            d1, d2, _ = st.columns([2, 2, 3])
            with d1:
                ui.download(img_export, f"Download image import file ({len(img_export):,})", ui.filename(project, "image-redirect-import"), "dl_img_import", primary=True)
            with d2:
                ui.download(img, "Download full image table", ui.filename(project, "image-matches"), "dl_img_matches")
        with v2:
            ui.heading("Images with no matching file", "Upload these to staging under the same filename, or leave them out of the import.")
            ui.table(img_missing, "img_missing_table")
            ui.download(img_missing, "Download missing images", ui.filename(project, "missing-images"), "dl_img_missing")
        with v3:
            ui.heading("Images hosted somewhere else", "These addresses are not on the live site's own domain, so links to them will break whatever you upload.")
            ui.table(img_external, "img_external_table")
            ui.download(img_external, "Download images on another domain", ui.filename(project, "images-other-domain"), "dl_img_external")
    else:
        ui.note("Add your <b>live image URLs</b> and <b>staging image files</b> above to match them.")

# ---------------------------------------------------------------------------
# Tab 3: missing pages
# ---------------------------------------------------------------------------

with tab_missing:
    if page_result is None:
        ui.note("Match your pages in the <b>Page redirects</b> tab first. Anything on the live site with no home on staging will appear here.")
    else:
        missing = page_result["missing"]
        ui.cards(
            [("Missing from staging", len(missing), "Live URLs with no staging page")]
            + [(f"{kind} pages", int(count), "", True) for kind, count in missing["Page type"].value_counts().head(4).items()]
        )
        if missing.empty:
            ui.note("<b>Nothing is missing.</b> Every live URL has a page to redirect to on staging.")
        else:
            ui.heading("Missing pages", "Edit the action, add an owner or a note, then export the list for the team.")
            kinds = sorted(missing["Page type"].unique())
            chosen = st.multiselect("Page type", kinds, placeholder="All page types", key="missing_type_filter")
            sheet = missing[missing["Page type"].isin(chosen)] if chosen else missing
            sheet = sheet.assign(Owner="", Notes="")[["Live URL", "Live path", "Page type", "Closest staging page", "Suggested action", "Owner", "Notes"]]
            edited = st.data_editor(
                sheet,
                width="stretch",
                hide_index=True,
                height=min(460, 38 * (len(sheet) + 1) + 6),
                disabled=["Live URL", "Live path", "Page type", "Closest staging page"],
                column_config={"Live URL": st.column_config.LinkColumn("Live URL")},
                key="missing_editor",
            )
            ui.download(edited, f"Download missing pages ({len(edited):,})", ui.filename(project, "missing-pages"), "dl_missing", primary=True)
        if image_result is not None and not image_result["missing"].empty:
            st.divider()
            ui.heading("Missing images", "Images on the live site with no matching file on staging.")
            ui.table(image_result["missing"], "missing_images_table", height=300)
            ui.download(image_result["missing"], "Download missing images", ui.filename(project, "missing-images"), "dl_missing_images")

# ---------------------------------------------------------------------------
# Tab 4: check an existing redirect map
# ---------------------------------------------------------------------------

with tab_audit:
    ui.note(
        "Already have a redirect map? Upload it here to check it before it goes into the store. "
        "It uses the <b>live</b> and <b>staging</b> lists from the Page redirects tab, so load those first for the full check."
    )
    map_file = st.file_uploader("Upload a redirect map", type=["csv", "tsv", "xlsx"], key="audit_file", help="A sheet with a 'from' column and a 'to' column.")
    map_frame = None
    if map_file is not None:
        try:
            kind, payload = load_file(map_file.name, map_file.getvalue())
            map_frame = payload if kind == "table" else None
        except Exception as error:
            st.error(f"Could not read {map_file.name}: {error}")
    elif use_sample and (SAMPLES / "redirect_map_to_check.csv").exists():
        map_frame = pd.read_csv(SAMPLES / "redirect_map_to_check.csv", dtype=str, keep_default_na=False)
        st.caption("Sample redirect map loaded.")

    if map_frame is not None and map_frame.shape[1] >= 2:
        columns = list(map_frame.columns)
        guess_from = next((c for c in columns if "from" in c.lower() or "source" in c.lower() or "old" in c.lower()), columns[0])
        guess_to = next((c for c in columns if c != guess_from and ("to" in c.lower().split() or "target" in c.lower() or "destination" in c.lower() or "new" in c.lower())), columns[1] if columns[1] != guess_from else columns[0])
        a, b, c = st.columns([2, 2, 2], vertical_alignment="bottom")
        from_col = a.selectbox("Redirect from column", columns, index=columns.index(guess_from), key="audit_from")
        to_col = b.selectbox("Redirect to column", columns, index=columns.index(guess_to), key="audit_to")
        shopify_rules = c.toggle("Apply Shopify rules", value=True, key="audit_shopify", help="Flags reserved paths and image paths that do not load on a Shopify store.")
        audit = run_audit(map_frame[[from_col, to_col]], tuple(live_urls), tuple(staging_urls), shopify_rules)
        issues, not_in_map, clean = audit["issues"], audit["not_in_map"], audit["clean"]
        blocking = issues[issues["Blocks import"] == "Yes"]
        ui.cards(
            [
                ("Rows in the map", len(map_frame), "Counting every row"),
                ("Rows with a blocking issue", blocking["Row"].nunique(), "Would fail or land on a 404"),
                ("Warnings", len(issues) - len(blocking), "Worth a look, will still import"),
                ("Live URLs not in the map", len(not_in_map), "Needs live URLs loaded" if not live_urls else "No redirect yet"),
                ("Clean rows", len(clean), "Ready to import", True),
            ]
        )
        if not staging_urls:
            st.caption("No staging URLs loaded, so destinations were not checked against staging.")
        t1, t2, t3 = st.tabs([f"Issues ({len(issues):,})", f"Live URLs not in the map ({len(not_in_map):,})", "Clean import file"])
        with t1:
            issue_filter = st.multiselect("Issue", sorted(issues["Issue"].unique()), placeholder="All issues", key="audit_issue_filter")
            shown = issues[issues["Issue"].isin(issue_filter)] if issue_filter else issues
            ui.table(shown, "audit_issues_table")
            ui.download(shown, "Download issues", ui.filename(project, "redirect-map-issues"), "dl_issues", primary=True)
        with t2:
            ui.heading("Live URLs with no redirect", "These are on the live site but have no row in the map.")
            ui.table(not_in_map, "audit_not_in_map_table")
            ui.download(not_in_map, "Download live URLs not in the map", ui.filename(project, "live-urls-not-in-map"), "dl_not_in_map")
        with t3:
            ui.heading("Rows that passed every blocking check", "Two columns, ready for the importer. Rows with warnings only are kept.")
            ui.table(clean, "audit_clean_table")
            ui.download(clean, f"Download clean import file ({len(clean):,})", ui.filename(project, "redirect-import-clean"), "dl_clean", primary=True)
    elif map_frame is not None:
        st.error("The map needs at least two columns: where the redirect comes from and where it goes.")

# ---------------------------------------------------------------------------
# Tab 5: help
# ---------------------------------------------------------------------------

with tab_help:
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown(
            """
#### How to use it

1. **Page redirects.** Load every URL from the live site and every URL from staging. The tool matches them by page name and builds the redirect map.
2. **Needs review.** Look through the similar-name matches. They are left out of the import file until you switch them on in the sidebar.
3. **Missing pages.** Anything on the live site with no home on staging is listed here. Add an owner or a note and export it for the team.
4. **Image redirects.** Load live image URLs and staging image files. Images are matched by filename and get their own import file.
5. **Check a redirect map.** Upload a finished map to catch duplicates, chains, broken cells, and destinations that do not exist.

Every table has its own **Download** button and every download is a CSV.

#### Where to get the lists

- **Live URLs:** a Screaming Frog export (the Address column), the site's sitemap, or a pasted list.
- **Staging URLs:** a crawl of staging, or Shopify's product and collection exports. Pick the Handle column and tell the tool what the handles are.
- **Images:** the Images tab of a crawl for live, and a Shopify Files export or a product export's Image Src column for staging.
            """
        )
    with right:
        st.markdown(
            """
#### How pages are matched

| Match | What it means |
|---|---|
| Exact | Same name on both sites, same kind of page |
| Close | Differs only by "and" or hyphens |
| Different page type | Same name, but a product on one side and a collection on the other |
| Fuzzy | A similar name. Always check these |
| Same URL | The path is identical, so no redirect is needed |
| Missing | Nothing on staging to redirect to |

#### Worth knowing before launch

- **Re-run close to launch.** Live URLs keep changing, especially preorder and sale pages.
- **Shopify stores paths in lowercase** and ignores case when matching, so two rows that differ only by case are duplicates.
- **A redirect only fires when the old path would 404.** It cannot override a page that exists.
- **Shopify image redirects** must point to `/cdn/shop/files/<filename>`.
- **Images on another domain** (a platform's CDN, for example) cannot be redirected from your store.
- **Test on staging first.** Old paths work on the staging domain the same way they will on the real one.
            """
        )
