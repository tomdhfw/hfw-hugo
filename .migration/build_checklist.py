#!/usr/bin/env python3
"""Build a content checklist (CSV + Markdown) reconciling every published
page/post that existed on the WP site against what's in the Hugo content
tree.

Outputs:
  .migration/content-checklist.csv  — import into Google Sheets
  .migration/content-checklist.md   — readable in GitHub or Slack

Columns:
  Type | Title | URL | WP source | In Hugo file | Hero image | Notes
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONTENT = ROOT / 'content'
CSV_IN = Path(__file__).parent / 'posts.csv'
CSV_OUT = Path(__file__).parent / 'content-checklist.csv'
MD_OUT = Path(__file__).parent / 'content-checklist.md'

# Heuristic groupings — based on the nav menu sections + obvious clusters.
SECTIONS = [
    ('Top-level pages', [
        'home', 'home-2', 'contact-us', 'job-posting',
        'privacy-policy',
    ]),
    ('Who We Are', [
        'our-mission', 'our-values', 'what-we-do', 'our-approach',
        'meet-the-team', 'what-makes-us-special', 'our-methodology',
        'vision-mission', 'our-vision-sovereignty',
        'travis-marsh', 'rebecca-young', 'jeff-schwaber',
    ]),
    ('B-Corp', ['certified-b-corp']),
    ('Clients', ['who-we-work-with', 'success-stories', 'what-they-say']),
    ('Thoughts — hubs', [
        'hfw-blog', 'resources', 'attracting-hiring-and-keeping-great-people',
        'books', 'teal', 'leadtogether',
    ]),
    ('Lead Together — content pages', None),    # auto-populated by prefix
    ('Resources / White papers', None),         # auto-populated by name
    ('Tools / Workshops / Guides', None),
    ('Blog posts (chronological)', None),
    ('Other pages', None),
]


def has_hero(md_path):
    """Read front matter and look for hero_image: line."""
    if not md_path.exists():
        return False
    try:
        with md_path.open() as f:
            in_fm = False
            for line in f:
                if line.strip() == '---':
                    if not in_fm:
                        in_fm = True
                        continue
                    break
                if in_fm and line.startswith('hero_image:'):
                    return True
    except Exception:
        pass
    return False


def main():
    rows = list(csv.DictReader(CSV_IN.open()))
    # Build a lookup of slug -> row + Hugo target
    enriched = []
    used = set()
    for r in rows:
        slug = r['post_name']
        is_post = r['post_type'] == 'post'
        rel_path = (Path('content') / 'hfw-blog' / f'{slug}.md') if is_post else (Path('content') / f'{slug}.md')
        full_path = ROOT / rel_path
        enriched.append({
            'slug': slug,
            'title': r['post_title'],
            'type': r['post_type'],
            'date': r['post_date'].split(' ')[0],
            'wp_url': f'https://humanfirstworks.com/{slug}/',
            'hugo_path': str(rel_path),
            'migrated': full_path.exists(),
            'has_hero': has_hero(full_path),
        })

    # Auto-populate dynamic sections
    by_slug = {e['slug']: e for e in enriched}

    leadtogether_slugs = sorted([s for s in by_slug if s.startswith('leadtogether-blog-') or s.startswith('leadtogether-')])
    SECTIONS[5] = (SECTIONS[5][0], [s for s in leadtogether_slugs if s not in [x for sec in SECTIONS[:5] if sec[1] for x in sec[1]]])

    resource_slugs = sorted([s for s in by_slug if 'white-paper' in s or s == 'whitepaper'])
    SECTIONS[6] = (SECTIONS[6][0], resource_slugs)

    tool_slugs = sorted([s for s in by_slug
                         if any(k in s for k in ('-guide', 'chartering', 'check-in', 'facilitator',
                                                 'workshop', 'classes', 'newsletter', 'lets-work'))
                         and s not in [x for sec in SECTIONS[:7] if sec[1] for x in sec[1]]])
    SECTIONS[7] = (SECTIONS[7][0], tool_slugs)

    post_slugs = sorted([e['slug'] for e in enriched if e['type'] == 'post'], reverse=True)
    SECTIONS[8] = (SECTIONS[8][0], post_slugs)

    # Anything not yet captured goes in "Other"
    captured = {s for sec in SECTIONS[:9] if sec[1] for s in sec[1]}
    other = sorted([e['slug'] for e in enriched if e['slug'] not in captured])
    SECTIONS[9] = (SECTIONS[9][0], other)

    # CSV
    with CSV_OUT.open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Section', 'Type', 'Title', 'WP URL', 'Hugo path',
                    'Date', 'Migrated', 'Has hero image', 'Reviewer notes'])
        for sec_name, slugs in SECTIONS:
            if not slugs:
                continue
            for s in slugs:
                e = by_slug.get(s)
                if not e:
                    continue
                w.writerow([
                    sec_name, e['type'], e['title'], e['wp_url'],
                    e['hugo_path'], e['date'],
                    'yes' if e['migrated'] else 'NO',
                    'yes' if e['has_hero'] else 'no',
                    '',
                ])

    # Markdown
    lines = []
    lines.append('# HFW Hugo migration — content checklist')
    lines.append('')
    total = len(enriched)
    migrated = sum(1 for e in enriched if e['migrated'])
    with_hero = sum(1 for e in enriched if e['has_hero'])
    pages = sum(1 for e in enriched if e['type'] == 'page')
    posts = sum(1 for e in enriched if e['type'] == 'post')
    lines.append(f'**Summary:** {total} items from WP ({pages} pages + {posts} blog posts). '
                 f'{migrated} migrated. {with_hero} have a hero image detected.')
    lines.append('')
    lines.append('Tick the box once you\'ve eyeballed the Hugo version of a page and confirmed nothing\'s missing. Flag anything off in the notes column on the Google Sheet copy.')
    lines.append('')
    for sec_name, slugs in SECTIONS:
        if not slugs:
            continue
        items_in_sec = [by_slug[s] for s in slugs if s in by_slug]
        if not items_in_sec:
            continue
        lines.append(f'## {sec_name} ({len(items_in_sec)})')
        lines.append('')
        for e in items_in_sec:
            check = 'x' if e['migrated'] else ' '
            hero_tag = ' 🖼️' if e['has_hero'] else ''
            title = e['title'].replace('|', '\\|')
            lines.append(f"- [{check}] **{title}**{hero_tag} — "
                         f"`/{e['slug']}/` ({e['type']}, {e['date']})")
        lines.append('')

    MD_OUT.write_text('\n'.join(lines))

    print(f'Wrote {CSV_OUT.relative_to(ROOT)} ({total} rows)')
    print(f'Wrote {MD_OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
