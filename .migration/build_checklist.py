#!/usr/bin/env python3
"""Build a content checklist reconciling every published page/post on WP
against what's in the Hugo content tree.

Outputs:
  .migration/content-checklist.csv   — import to Google Sheets
  .migration/content-checklist.md    — readable in GitHub/Slack
  .migration/content-checklist.html  — standalone, projectable in a meeting

Columns: Section | Type | Title | WP URL | Date | Migrated? | Hero image? | Notes
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
CONTENT = ROOT / 'content'
CSV_IN = Path(__file__).parent / 'posts.csv'
CSV_OUT = Path(__file__).parent / 'content-checklist.csv'
MD_OUT = Path(__file__).parent / 'content-checklist.md'
HTML_OUT = Path(__file__).parent / 'content-checklist.html'

# Pre-known concerns to flag in the Notes column at generation time, so
# the team sees what's already on the polish list at a glance.
KNOWN_NOTES = {
    'meet-the-team': 'Polish: prod uses a 2-col / 3-col team grid; ours is currently single-column. Restructure pending.',
    'home': 'Custom Hugo homepage layout is in place at / — review hero copy + section cards.',
    'home-2': 'Old WP draft homepage — confirm whether to keep or delete.',
    'hfw-blog': 'Now a real Hugo section; lists all 60 posts dynamically with pagination.',
    'our-values': 'Teal value-card theming added; image-offset frames included.',
    'what-we-do': 'Service cards now in CSS Grid (was flat single-column).',
    'our-mission': 'Hero + content layout adjusted; padding-column wrap fix landed.',
    'certified-b-corp': 'B-Corp footer badge also links here.',
    'travis-marsh': 'Team-member profile page.',
    'rebecca-young': 'Team-member profile page.',
    'jeff-schwaber': 'Team-member profile page.',
}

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
                    KNOWN_NOTES.get(e['slug'], ''),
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

    # Self-contained HTML for projecting in a meeting (no repo needed)
    rows_html = []
    rows_html.append('<table>')
    rows_html.append('<thead><tr>'
                     '<th>Section</th><th>Type</th><th>Title</th>'
                     '<th>WP URL</th><th>Date</th>'
                     '<th>Migrated</th><th>Hero</th><th>Notes</th>'
                     '</tr></thead><tbody>')
    for sec_name, slugs in SECTIONS:
        if not slugs:
            continue
        for s in slugs:
            e = by_slug.get(s)
            if not e:
                continue
            note = KNOWN_NOTES.get(e['slug'], '')
            mig = '<span class="ok">✓</span>' if e['migrated'] else '<span class="bad">✗</span>'
            hero = '<span class="ok">✓</span>' if e['has_hero'] else '<span class="muted">—</span>'
            rows_html.append(
                f'<tr><td class="sec">{sec_name}</td>'
                f'<td>{e["type"]}</td>'
                f'<td class="title">{e["title"]}</td>'
                f'<td><a href="{e["wp_url"]}" target="_blank" rel="noopener">{e["slug"]}</a></td>'
                f'<td class="date">{e["date"]}</td>'
                f'<td class="ctr">{mig}</td>'
                f'<td class="ctr">{hero}</td>'
                f'<td class="note">{note}</td>'
                f'</tr>'
            )
    rows_html.append('</tbody></table>')
    table_html = '\n'.join(rows_html)
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>HFW Hugo migration — content checklist</title>
<style>
  body {{ font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
         color: #2c2c2c; max-width: 1280px; margin: 32px auto; padding: 0 24px; }}
  h1 {{ font-size: 28px; margin-bottom: 8px; }}
  .summary {{ background: #f5f7fa; padding: 14px 18px; border-radius: 6px;
              border-left: 4px solid #FEB52D; margin: 16px 0 28px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #e7e9ee; vertical-align: top; }}
  thead th {{ background: #3E455B; color: #fff; font-weight: 600;
              position: sticky; top: 0; }}
  tr:hover {{ background: #fafbfc; }}
  td.sec {{ color: #6b7187; font-size: 12px; }}
  td.title {{ font-weight: 600; }}
  td.date {{ font-variant-numeric: tabular-nums; color: #6b7187; }}
  td.ctr {{ text-align: center; }}
  td.note {{ font-size: 12px; color: #4a5060; max-width: 320px; }}
  .ok {{ color: #0a8a2a; font-weight: bold; }}
  .bad {{ color: #c0392b; font-weight: bold; }}
  .muted {{ color: #b9bcc6; }}
  a {{ color: #2667a3; }}
  a:hover {{ color: #FEB52D; }}
</style>
</head>
<body>
<h1>HFW Hugo migration — content checklist</h1>
<div class="summary">
  <strong>{total}</strong> items from WP &nbsp;·&nbsp;
  <strong>{pages}</strong> pages + <strong>{posts}</strong> blog posts &nbsp;·&nbsp;
  <strong>{migrated}</strong> migrated &nbsp;·&nbsp;
  <strong>{with_hero}</strong> with hero image
  <br><br>
  Use this list to walk every URL on Friday: open the WP version (link in URL column) alongside the Vercel preview and confirm nothing was dropped.
</div>
{table_html}
</body>
</html>"""
    HTML_OUT.write_text(html)

    print(f'Wrote {CSV_OUT.relative_to(ROOT)} ({total} rows)')
    print(f'Wrote {MD_OUT.relative_to(ROOT)}')
    print(f'Wrote {HTML_OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
