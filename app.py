"""Redirect Mapper: match live URLs to staging, find what is missing, export CSVs.

Run locally with:  streamlit run app.py
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
import streamlit as st

import rm_core as core
import rm_inputs as inputs
import rm_samples as samples
import rm_ui as ui

st.set_page_config(page_title="Redirect Mapper | Q Agency", page_icon="🔀", layout="wide")
ui.apply_theme()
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


@st.cache_data(show_spinner="Working through existing redirects and 404s…")
def run_existing(status: pd.DataFrame, staging: tuple, domain: str, ignore: tuple, threshold: int, use_fuzzy: bool):
    return core.review_existing(status, staging, live_domain=domain, ignore_from=ignore, fuzzy_threshold=threshold, use_fuzzy=use_fuzzy)


@st.cache_data(show_spinner="Checking the map…")
def run_audit(frame: pd.DataFrame, live: tuple, staging: tuple, shopify: bool):
    return core.audit_map(frame, live, staging, shopify_rules=shopify)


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

def url_source(key: str, noun: str, value_kinds: list[str], sample: tuple = (), allow_sitemap: bool = True, prefer: tuple = ()) -> list[str]:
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

    if use_sample and sample:
        urls += list(sample)

    urls = core.clean_list(urls)
    ui.pill(len(urls), noun + " loaded")
    return urls


def most_common_host(urls: list[str]) -> str:
    hosts = Counter(host for host in (core.host_of(u) for u in urls[:2000]) if host)
    return hosts.most_common(1)[0][0] if hosts else ""


tab_pages, tab_existing, tab_images, tab_missing, tab_audit, tab_help = st.tabs(
    ["Page redirects", "Existing 301s and 404s", "Image redirects", "Missing pages", "Check a redirect map", "How to use"]
)

# ---------------------------------------------------------------------------
# Tab 1: page redirects
# ---------------------------------------------------------------------------

with tab_pages:
    left, right = st.columns(2, gap="large")
    with left:
        ui.heading("Live site URLs", "Every URL on the current site: a crawl export, a sitemap, or a pasted list.")
        live_urls = url_source("live", "live URLs", [inputs.AS_URL], tuple(samples.LIVE_URLS), prefer=("address", "url"))
    with right:
        ui.heading("Staging site URLs", "Every page on the new site. For Shopify, product and collection exports with a Handle column work too.")
        staging_urls = url_source("staging", "staging URLs", inputs.PAGE_VALUE_KINDS, tuple(samples.STAGING_URLS), prefer=("url", "address", "handle"))

# ---------------------------------------------------------------------------
# Tab 2 inputs: what the live site does today (read before pages are matched)
# ---------------------------------------------------------------------------

with tab_existing:
    ui.note(
        "Some live URLs <b>already redirect (301)</b> and some <b>already fail (404)</b>. "
        "An existing redirect points at a page that is about to move, so it needs a new destination too. "
        "Load the statuses below to see which existing redirects need adjusting."
    )
    status_rows: list[tuple] = []
    left, right = st.columns(2, gap="large")
    with left:
        ui.heading("From a crawl or a redirect list", "A crawl export with a status code column, a list of the redirects on the current site, or a list of 404s from Search Console.")
        status_files = st.file_uploader(
            "Upload status files",
            type=["csv", "tsv", "xlsx"],
            accept_multiple_files=True,
            key="status_files",
            help="Screaming Frog's internal export works as it is: Address, Status Code, and Redirect URL are picked up automatically.",
        )
        for file in status_files or []:
            try:
                kind, payload = load_file(file.name, file.getvalue())
            except Exception as error:
                st.error(f"Could not read {file.name}: {error}")
                continue
            if kind != "table":
                st.error(f"{file.name} needs to be a sheet with a URL column.")
                continue
            columns = list(payload.columns)
            g_url, g_status, g_target = inputs.guess_status_columns(payload)
            status_options = columns + [inputs.ALL_REDIRECTS, inputs.ALL_NOT_FOUND]
            target_options = [inputs.NO_TARGET] + columns
            st.caption(file.name)
            c1, c2, c3 = st.columns(3)
            url_col = c1.selectbox("URL column", columns, index=columns.index(g_url), key=f"status_url_{file.name}")
            status_col = c2.selectbox("Status code", status_options, index=status_options.index(g_status), key=f"status_code_{file.name}")
            target_col = c3.selectbox("Redirect target", target_options, index=target_options.index(g_target), key=f"status_target_{file.name}")
            status_rows += inputs.status_rows(payload, url_col, status_col, target_col)
    with right:
        ui.heading("Check the live site now", "Requests each URL once and records whether it loads, redirects, or fails.")
        extra_urls = st.text_area("Extra URLs to check", key="status_extra", height=100, placeholder="Old URLs that are not in your live list, one per line", help="For example old URLs with backlinks, or the Not found list from Search Console.")
        candidates = core.clean_list(live_urls + inputs.parse_text(extra_urls))
        c1, c2 = st.columns(2)
        check_limit = c1.number_input("Most URLs to check", min_value=1, max_value=20000, value=2000, step=500, key="status_limit", help="About 8 to 10 URLs a second. 2,000 takes roughly four minutes.")
        check_base = c2.text_input("Live site address", key="status_base", placeholder=most_common_host(candidates) or "www.example.com.au", help="Only needed when your URLs are paths without a domain.")
        st.caption(f"{len(candidates):,} URLs available to check: the live URLs from the Page redirects tab plus any extras above.")
        if st.button("Check live statuses", type="primary", disabled=not candidates, key="status_go", icon=":material/network_check:"):
            batch = candidates[: int(check_limit)]
            bar = st.progress(0.0, text="Checking…")
            st.session_state["status_live"] = inputs.check_statuses(
                batch,
                base_url=check_base or most_common_host(candidates),
                progress=lambda done, total: bar.progress(done / total, text=f"Checked {done:,} of {total:,}"),
            )
            bar.empty()
        checked = st.session_state.get("status_live", [])
        if checked:
            st.caption(f"{len(checked):,} URLs checked on the live site.")
            if st.button("Clear live check results", key="status_clear"):
                st.session_state["status_live"] = []
                st.rerun()
        status_rows += checked
    if use_sample:
        status_rows += samples.STATUS_ROWS
    status = core.status_table(status_rows)

status_by_path = dict(zip(status["Path"].str.lower(), status["Status"]))


# A URL that only redirects to itself (http to https, www, trailing slash) is still a real page.
status_target = dict(zip(status["Path"].str.lower(), status["Target"]))


def loads_normally(url: str) -> bool:
    path = core.to_path(url).lower()
    code = status_by_path.get(path)
    if code is None or code == 0 or 200 <= code < 300:
        return True
    target = status_target.get(path, "")
    return bool(target) and 300 <= code < 400 and core.to_path(target).lower().rstrip("/") == path.rstrip("/")


live_for_pages = [url for url in live_urls if loads_normally(url)]
already_handled = len(live_urls) - len(live_for_pages)

with tab_pages:
    page_result = None
    export = pd.DataFrame(columns=["Redirect from", "Redirect to"])
    if live_for_pages and staging_urls:
        page_result = run_pages(tuple(live_for_pages), tuple(staging_urls), ignore_from, threshold, use_fuzzy)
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
        if already_handled:
            st.caption(f"{already_handled:,} live URLs already redirect or fail on the live site, so they are left out here and handled in the Existing 301s and 404s tab.")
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
        if need:
            ui.note(f"Add your <b>{' and '.join(need)}</b> above to start matching, or switch on <b>Load sample data</b> in the sidebar.")
        else:
            ui.note("Every live URL you loaded already redirects or fails, so there is nothing to match here. See the <b>Existing 301s and 404s</b> tab.")

# ---------------------------------------------------------------------------
# Tab 2 results: existing 301s and 404s
# ---------------------------------------------------------------------------

with tab_existing:
    if status.empty:
        ui.note("Upload a crawl with status codes, or run a live check above, to see the existing redirects and 404s.")
    elif not staging_urls:
        ui.cards([("URLs with a status", len(status), "Loaded"), ("Existing redirects", int(status["Status"].between(300, 399).sum()), "3xx on the live site"), ("Existing 404s", int(status["Status"].isin([404, 410]).sum()), "Not found on the live site")])
        ui.note("Add your <b>staging URLs</b> in the Page redirects tab so each existing redirect can be pointed at its new page.")
    else:
        existing = run_existing(status, tuple(staging_urls), most_common_host(live_urls) or most_common_host(list(status["URL"])), ignore_from, threshold, use_fuzzy)
        old_redirects, not_found, other_errors = existing["redirects"], existing["not_found"], existing["other"]
        adjust = old_redirects[old_redirects["Needs adjusting"] == "Yes"]
        recoverable = not_found[not_found["Action"] == core.NOT_FOUND_REDIRECT]
        existing_import = core.existing_export(old_redirects, not_found, include_review=include_review)
        combined = pd.concat([existing_import, export], ignore_index=True)
        combined = combined[~combined["Redirect from"].str.lower().duplicated()].reset_index(drop=True)
        st.divider()
        ui.cards(
            [
                ("URLs with a status", len(status), "From your files and live checks"),
                ("Existing redirects", len(old_redirects), "3xx on the live site today"),
                ("Need adjusting", len(adjust), "New destination, chain, or broken"),
                ("Existing 404s", len(not_found), "Not found on the live site today"),
                ("404s with a new home", len(recoverable), "An equivalent page is on staging", True),
            ]
        )
        e1, e2, e3, e4 = st.tabs([f"Existing redirects ({len(old_redirects):,})", f"Existing 404s ({len(not_found):,})", f"Other errors ({len(other_errors):,})", "Import files"])
        with e1:
            ui.heading("Where each existing redirect should go now", "Each one is followed to the end of its chain, then pointed at that page's new home on staging.")
            a, b = st.columns([3, 2], vertical_alignment="bottom")
            action_filter = a.multiselect("Action", sorted(old_redirects["Action"].unique()), placeholder="All actions", key="existing_action_filter")
            only_adjust = b.toggle("Only show the ones that need adjusting", value=True, key="existing_only_adjust")
            shown = adjust if only_adjust else old_redirects
            if action_filter:
                shown = shown[shown["Action"].isin(action_filter)]
            ui.table(shown, "existing_redirects_table")
            st.caption(f"Showing {len(shown):,} of {len(old_redirects):,} existing redirects.")
            d1, d2, _ = st.columns([2, 2, 3])
            with d1:
                ui.download(adjust, f"Download redirects to adjust ({len(adjust):,})", ui.filename(project, "existing-redirects-to-adjust"), "dl_existing_adjust", primary=True)
            with d2:
                ui.download(old_redirects, "Download all existing redirects", ui.filename(project, "existing-redirects"), "dl_existing_all")
        with e2:
            ui.heading("Pages that already fail", "A 404 with an equivalent page on staging is worth redirecting. The rest can stay as 404s unless they have links or traffic.")
            ui.table(not_found, "existing_404_table")
            ui.download(not_found, f"Download existing 404s ({len(not_found):,})", ui.filename(project, "existing-404s"), "dl_existing_404", primary=True)
        with e3:
            ui.heading("Other errors", "Server errors, blocked pages, and URLs that could not be reached. Check these by hand.")
            ui.table(other_errors, "existing_other_table", height=300)
            ui.download(other_errors, "Download other errors", ui.filename(project, "live-other-errors"), "dl_existing_other")
        with e4:
            ui.heading("Ready to import", "Existing redirects with their new destinations, plus the 404s that have an equivalent page. Rows that need review follow the sidebar setting.")
            ui.table(existing_import, "existing_import_table", height=300)
            d1, d2, _ = st.columns([2, 2, 3])
            with d1:
                ui.download(existing_import, f"Download existing-redirect import file ({len(existing_import):,})", ui.filename(project, "existing-redirect-import"), "dl_existing_import", primary=True)
            with d2:
                ui.download(combined, f"Download combined import file ({len(combined):,})", ui.filename(project, "redirect-import-combined"), "dl_combined")
            st.caption("The combined file is this list plus the import file from the Page redirects tab, with duplicate sources removed.")

# ---------------------------------------------------------------------------
# Tab 3: image redirects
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
        live_images = url_source("live_img", "live images", [inputs.AS_FILENAME], tuple(samples.LIVE_IMAGES), allow_sitemap=False, prefer=("address", "image src", "src", "url"))
    with right:
        ui.heading("Staging image files", "Filenames or URLs of the images on the new site, such as a Shopify Files export.")
        staging_images = url_source("staging_img", "staging images", [inputs.AS_FILENAME], tuple(samples.STAGING_IMAGES), allow_sitemap=False, prefer=("url", "filename", "image src", "src"))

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
    elif use_sample:
        map_frame = pd.DataFrame(samples.REDIRECT_MAP, columns=["Redirect from", "Redirect to"])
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
2. **Existing 301s and 404s.** Load a crawl with status codes, or check the live site from the tool. Every existing redirect is followed to the end and given its new destination, and every 404 is checked for an equivalent page.
3. **Needs review.** Look through the similar-name matches. They are left out of the import files until you switch them on in the sidebar.
4. **Missing pages.** Anything on the live site with no home on staging is listed here. Add an owner or a note and export it for the team.
5. **Image redirects.** Load live image URLs and staging image files. Images are matched by filename and get their own import file.
6. **Check a redirect map.** Upload a finished map to catch duplicates, chains, broken cells, and destinations that do not exist.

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

- **Existing redirects need new destinations.** If /old already goes to /current, and /current is moving, /old must go straight to the new page or it becomes a chain.
- **A redirect to the home page is often a removed page.** Some platforms send deleted products there instead of returning a 404.
- **Re-run close to launch.** Live URLs keep changing, especially preorder and sale pages.
- **Shopify stores paths in lowercase** and ignores case when matching, so two rows that differ only by case are duplicates.
- **A redirect only fires when the old path would 404.** It cannot override a page that exists.
- **Shopify image redirects** must point to `/cdn/shop/files/<filename>`.
- **Images on another domain** (a platform's CDN, for example) cannot be redirected from your store.
- **Test on staging first.** Old paths work on the staging domain the same way they will on the real one.
            """
        )
