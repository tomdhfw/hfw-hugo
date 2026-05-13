# Human First Works — Hugo site

Static site for humanfirstworks.com, migrated from WordPress/Elementor.

## Local dev

```
hugo server
```

Visit http://127.0.0.1:1313.

## Build

```
hugo
```

Output goes to `public/`.

## Theme

[PaperMod](https://github.com/adityatelange/hugo-PaperMod) as a git submodule under `themes/PaperMod`. After cloning, run:

```
git submodule update --init --recursive
```

## Content

- `content/<slug>.md` — pages (e.g. `/our-mission/`, `/meet-the-team/`)
- `content/posts/<slug>.md` — blog posts; `url:` in front matter preserves the original flat `/<slug>/` permalinks from WP.
- `static/wp-content/uploads/` — media assets, copied as-is from the WP install so existing `<img src="/wp-content/uploads/...">` references keep working.

## Migration

The `.migration/` directory contains the pipeline used to bootstrap this site from the WordPress staging environment. The scripts there (`extract.py`, `migrate.py`) read rendered HTML from the local WP staging at `http://localhost:8080`, strip Elementor chrome, and write Markdown + front matter into `content/`.

To re-run a migration against an updated WP staging snapshot:

```
docker compose run --rm wpcli wp post list --post_type=page,post --post_status=publish --fields=ID,post_type,post_name,post_date,post_title --format=csv --posts_per_page=10000 > .migration/posts.csv
python3 .migration/migrate.py
```
