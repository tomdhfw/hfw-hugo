# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Static Hugo site for **humanfirstworks.com**, migrated from a WordPress/Elementor install. Theme is **PaperMod**, included as a git submodule at `themes/PaperMod`. Hosted on Vercel (`vercel.json` pins `HUGO_VERSION=0.161.1`, builds with `hugo --gc --minify`, deploys from `main`).

After fresh clone:

```
git submodule update --init --recursive
```

## Common commands

| Task | Command |
| --- | --- |
| Local dev server (http://127.0.0.1:1313) | `hugo server` |
| Production build (output in `public/`) | `hugo --gc --minify` |
| Re-run WP→Hugo migration | `python3 .migration/migrate.py` (needs WP staging at `http://localhost:8080`) |
| Re-detect hero images for pages | `python3 .migration/inject_heroes.py` |
| Rebuild content reconciliation checklist | `python3 .migration/build_checklist.py` |

There are no JS/TS tests, no linter, and no package.json — this is a pure Hugo site. Vercel's `installCommand` is intentionally a no-op.

## Layering on top of PaperMod

Files in `layouts/` **override** PaperMod files of the same path. Keep overrides minimal — most behavior should come from the upstream theme.

Substantive (HFW-specific) overrides:

- `layouts/baseof.html` — adds a `has-hero` body class when a page declares `hero_image` (CSS uses this to switch the header into overlay mode), and a `page-<slug>` class for per-page CSS hooks.
- `layouts/single.html` — renders an optional hero strip (`hfw-page-hero` + `hfw-page-title-block`) when front matter declares `hero_image`. **Date + reading-time meta are only shown on blog posts** (`Section == "hfw-blog"`); other pages suppress the meta block.
- `layouts/home.html` — fully custom homepage (hero, three pillar cards, B-Corp strip). Hugo picks this over PaperMod's list template at `/`. The migrated `content/home.md` is preserved at `/home/` via its `url:` front matter so it's not lost.
- `layouts/hfw-blog/list.html` — custom listing for `/hfw-blog/`: each post is a WP-style card (hero image on one side, slate-framed title + italic excerpt + READ MORE on the other), with sides alternating down the page. Posts without a `hero_image` get one cycled from a 3-image fallback set (most migrated posts lost their featured image). The page title/intro reuse the `hfw-page-hero` CSS so paginated pages keep the same look. Styled by `12-hfw-blog-list.css`.
- `layouts/_partials/header.html`, `layouts/_partials/footer.html` — HFW-branded chrome.
- `layouts/partials/extend_head.html` — load order for `assets/css/extended/*.css`.

Minimal upstream patches (near-byte-identical to PaperMod, kept only for a one-line fix):

- `layouts/list.html`, `layouts/_partials/post_nav_links.html` — swap upstream's `.Permalink` / `| absURL` for `.RelPermalink` / `| relURL` on internal nav + pagination links. The site's `baseURL = https://humanfirstworks.com/` (correct for canonical/OG/sitemap) was otherwise baked into post links, sending Vercel-preview clicks to the still-WP-hosted apex domain.
- `layouts/_partials/templates/opengraph.html`, `layouts/rss.xml` — swap the deprecated `.Language.LanguageCode` for `.Language.Locale` (deprecated in Hugo 0.158).

CSS layers in `assets/css/extended/` are numbered (`01-fonts.css` … `12-hfw-blog-list.css`); the prefix controls load order, and new sections get the next number. `02-hfw-theme.css` is the source of truth for the HFW palette and PaperMod token overrides (slate `#3E455B`, yellow `#FEB52D`, sky `#9CB7D1`, cream `#FAFAF6`, `--main-width: 1080px`).

## Content model

- `content/<slug>.md` — top-level pages (`/our-mission/`, `/meet-the-team/`, etc.).
- `content/hfw-blog/<slug>.md` — blog posts, real Hugo section, paginated list at `/hfw-blog/`.
- Some legacy pages also exist as flat `content/leadtogether-blog-*.md` files — those preserve original WP permalinks via `url:` front matter and are **not** part of the `hfw-blog` section.

Front matter conventions worth knowing:

- `url:` is used liberally to preserve original WP permalinks; do not rename slugs without checking `url:` first.
- `hero_image:` (path under `/wp-content/uploads/...`) drives the hero strip in `layouts/single.html` and the `has-hero` body class in `layouts/baseof.html`. Optional `hero_eyebrow:` adds a kicker line above the title.
- Body Markdown may contain raw HTML wrappers `<div class="hfw-grid hfw-grid-N">` + `<div class="hfw-cell">`; these are emitted by the migration pipeline to recreate Elementor multi-column layouts. `markup.goldmark.renderer.unsafe = true` in `hugo.toml` is what lets these render. **Do not strip these classes** — `assets/css/extended/07-hfw-grid.css` styles them as a responsive CSS Grid.

Media lives at `static/wp-content/uploads/` and is copied as-is so existing `<img src="/wp-content/uploads/...">` references from migrated content keep resolving.

## The `.migration/` pipeline

`.migration/` contains the bootstrap pipeline used to convert the WP staging site into Hugo content. Treat it as a re-runnable importer rather than ephemeral scripts.

- `extract.py` — given one rendered WP/Elementor HTML file, finds the `elementor-<page-id>` wrapper, drops chrome (nav, footer, social, newsletter via `CHROME_CLASS_HINTS`/`FOOTER_MARKERS`/`HEADER_MARKERS`), converts multi-column Elementor sections into `hfw-grid`/`hfw-cell` divs, unwraps presentational layout tags, and emits clean HTML.
- `migrate.py` — batch driver: reads `.migration/posts.csv` (a WP-CLI export of all published pages+posts), fetches each from `http://localhost:8080/<slug>/`, runs the `extract.py` pipeline, pipes through `pandoc` to GFM Markdown, then writes `content/<slug>.md` (pages) or `content/hfw-blog/<slug>.md` (posts) with Hugo front matter. The `PRESERVED_CLASSES` set (shared with `extract.py`) guarantees `hfw-grid*` / `hfw-cell` survive the round trip.
- `inject_heroes.py` — for each page (not posts), refetches the WP HTML and detects the first non-chrome section's CSS background-image, then patches `hero_image:` into the page's front matter. Idempotent — skips pages already set.
- `build_checklist.py` — reconciles `posts.csv` against the Hugo content tree and writes `content-checklist.{csv,md,html}` for migration QA. The CSV is the **only** generated artifact in `.migration/` that's checked in (see `.gitignore`).

If the migration is re-run, the typical flow is:

```
docker compose run --rm wpcli wp post list --post_type=page,post --post_status=publish \
  --fields=ID,post_type,post_name,post_date,post_title --format=csv --posts_per_page=10000 \
  > .migration/posts.csv
python3 .migration/migrate.py
python3 .migration/inject_heroes.py
python3 .migration/build_checklist.py
```

`migrate.py` requires `bs4` and the `pandoc` binary on PATH.
