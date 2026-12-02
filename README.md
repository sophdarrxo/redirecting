# Redirect Mapper

A Streamlit tool for site migrations. Give it the URLs from the live site and the URLs from staging, and it:

- matches every live URL to its staging page and builds the redirect map
- lists everything on the live site that is **missing from staging**, ready to send to the team
- handles **image redirects** separately, matched by filename
- checks a **finished redirect map** for duplicates, chains, broken cells, and dead destinations

Every table has a download button and every download is a CSV. Import files use the two columns Shopify's redirect importer expects: `Redirect from` and `Redirect to`.

Nothing uploaded is stored. Data lives in the browser session only.

## Run it locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Then open http://localhost:8501. Switch on **Load sample data** in the sidebar to see every tab filled in with a made-up store.

## Host it on Streamlit Community Cloud

1. Create a GitHub repository and upload everything in this folder, keeping the folder structure (including the hidden `.streamlit` folder, which holds the Q Agency theme).
2. Go to https://share.streamlit.io, choose **Create app**, and pick the repository.
3. Set the main file path to `app.py` and deploy.

The app is public by default on the free tier. To restrict it to Q Agency staff, set the app's sharing to private in the Streamlit dashboard and invite viewers by email.

## The tabs

| Tab | What goes in | What comes out |
|---|---|---|
| Page redirects | Live URLs and staging URLs | Redirect import file, full match table, rows to review, staging pages with no redirect |
| Image redirects | Live image URLs and staging image files | Image import file, images with no file on staging, images on another domain |
| Missing pages | Nothing (uses the Page redirects result) | An editable list of missing pages with owner and notes, and missing images |
| Check a redirect map | A from/to sheet | Issues list, live URLs not in the map, a clean import file |
| How to use | | Steps, match types, and launch notes |

### Accepted inputs

- CSV, TSV, or Excel exports. Pick the column that holds the URLs. Screaming Frog's `Address` column is picked automatically.
- Sitemap XML files, or a sitemap address to fetch.
- Text files or a pasted list, one URL per line.
- Shopify product, collection, and page exports. Choose the `Handle` column and tell the tool what the handles are, and it builds `/products/…`, `/collections/…`, or `/pages/…` for you. This is the way in when staging is password-protected and cannot be crawled.

Several files can be loaded on each side and are combined.

## How pages are matched

Each URL is reduced to the name in its last path segment, lowercased, with `&` read as `and` and punctuation removed. Matching then runs in this order:

1. **Same URL**: identical path on both sites, so no redirect is needed.
2. **Exact**: same name and the same kind of page. A brand page counts as a collection, and a policy counts as a page.
3. **Close**: the names differ only by `and` or hyphens (`salt-pepper` and `salt-and-pepper`).
4. **Different page type**: same name, but a product on one side and a collection on the other. Flagged for review.
5. **Fuzzy**: a similar name above the threshold set in the sidebar. Flagged for review.
6. **Missing**: nothing to redirect to. The closest staging page is shown as a hint.

Rows flagged for review stay out of the import file until **Include rows that need review** is switched on.

The sidebar setting **Ignore the rest of a live URL after** trims words such as `preorder`, so `ceramic-pour-over-preorder---eta-march` matches `ceramic-pour-over`.

## Image redirects

Images are matched by filename without regard to case. A different extension (`.jpeg` and `.jpg`) and Shopify's size or duplicate suffixes are tolerated and labelled.

Three destination styles are available:

- **Shopify store path**: `/cdn/shop/files/<filename>`. This is the path that loads on a Shopify store's own domain. `/s/files/1/…` returns a 404 there.
- **Staging image URL exactly as supplied**
- **Custom prefix + filename**, for other platforms

Images hosted on a domain other than the live site (a platform CDN, for example) are listed separately. A redirect on the store cannot catch requests to someone else's domain.

## Checks run on an existing map

Blank cells, spreadsheet errors such as `#VALUE!`, sources that are full URLs or lack a leading slash, duplicate sources (case ignored, as Shopify stores paths in lowercase), rows that redirect to themselves, redirect chains, destinations that do not exist on staging, sources no longer on the live site, live URLs with no row, Shopify's reserved paths, and Shopify image paths that will 404.

## Project layout

```
app.py                  Streamlit interface
redirect_tool/core.py   Matching, image, and audit logic (no Streamlit code)
redirect_tool/inputs.py Reading uploads, pasted lists, and sitemaps
redirect_tool/ui.py     Q Agency styling and display helpers
.streamlit/config.toml  Theme: Q Agency purple and Google Sans
sample_data/            A small made-up store used by "Load sample data"
tests/test_core.py      Unit tests for the matching logic
```

Run the tests with:

```bash
pip install pytest
pytest
```

## Changing the brand

Colours and the font are set in two places: `.streamlit/config.toml` for Streamlit's own widgets, and the constants at the top of `redirect_tool/ui.py` for the header, cards, and callouts.
