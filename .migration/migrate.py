#!/usr/bin/env python3
"""Batch-migrate WP pages+posts from local staging into Hugo content/.

Reads .migration/posts.csv (from `wp post list ...`), for each row:
  1. Fetches http://localhost:8080/<slug>/ HTML
  2. Extracts main content via extract.py logic (imported)
  3. Converts HTML -> GFM Markdown via pandoc subprocess
  4. Writes content/<slug>.md (for pages) or content/posts/<slug>.md (for posts)
     with Hugo front matter (title, url, date, draft).

Logs success/failures to .migration/migrate.log.
"""
import csv
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import extract  # sibling module in .migration/

ROOT = Path(__file__).parent.parent  # ~/hfw-hugo
BASE_URL = 'http://localhost:8080'

def fetch(slug):
    url = f'{BASE_URL}/{slug}/'
    req = urllib.request.Request(url, headers={'User-Agent': 'hfw-migrator/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', errors='replace')

def extract_content(html):
    """Run the same pipeline as extract.py, but on a string instead of a file."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    body = soup.body
    if not body:
        raise RuntimeError('no <body>')
    body_classes = ' '.join(body.get('class', []))
    m = re.search(r'(?:page-id|postid)-(\d+)', body_classes)
    if not m:
        raise RuntimeError('no page-id/postid-NNNN')
    pid = m.group(1)
    wrapper = soup.find('div', class_=f'elementor-{pid}')
    if not wrapper:
        # Fall back to body — non-Elementor page
        wrapper = body

    # Mirror extract.py logic
    FOOTER_MARKERS = (
        '© Copyright', 'Privacy Policy', 'Website by Alloire',
        'connect@humanfirstworks', 'Give an Email',
        '650-701-7049', 'B-Corp-Logo',
    )
    HEADER_MARKERS = (
        'Who We Are Our Mission Our Values',
        'HFW-Logo-Stroke',
    )
    for section in list(wrapper.find_all('section', recursive=False)):
        text = ' '.join(section.stripped_strings)
        section_html = str(section)
        if any(mk in text for mk in FOOTER_MARKERS + HEADER_MARKERS):
            section.decompose()
        elif any(mk in section_html for mk in HEADER_MARKERS):
            section.decompose()

    for tag in wrapper.find_all(['script', 'style', 'nav', 'header', 'footer']):
        tag.decompose()
    for tag in list(wrapper.find_all(True)):
        if tag.attrs is None:
            continue
        if extract.is_chrome(tag):
            tag.decompose()

    for section in list(wrapper.find_all('section', recursive=False)):
        if not ' '.join(section.stripped_strings).strip():
            section.decompose()

    for tag in list(wrapper.find_all(['div', 'section', 'article', 'aside', 'span'])):
        if tag.attrs is None:
            continue
        tag.unwrap()

    wrapper = BeautifulSoup(str(wrapper), 'html.parser')

    for tag in wrapper.find_all(True):
        for attr in ('class', 'id', 'style', 'role', 'tabindex',
                     'aria-label', 'aria-hidden', 'aria-expanded',
                     'aria-haspopup', 'aria-controls', 'aria-current',
                     'data-id', 'data-element_type', 'data-e-type',
                     'data-widget_type', 'data-settings', 'fetchpriority',
                     'decoding', 'loading', 'sizes', 'srcset'):
            if attr in tag.attrs:
                del tag.attrs[attr]
        for attr in list(tag.attrs.keys()):
            if attr.startswith('data-'):
                del tag.attrs[attr]

    html = wrapper.decode()
    html = html.replace(f'{BASE_URL}/', '/')
    return html

def to_markdown(html):
    """Pipe HTML through pandoc -> GFM markdown."""
    r = subprocess.run(
        ['pandoc', '-f', 'html', '-t', 'gfm', '--wrap=preserve'],
        input=html, capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        raise RuntimeError(f'pandoc failed: {r.stderr}')
    return r.stdout

def yaml_quote(s):
    """Quote a string for YAML front matter, escaping double quotes."""
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'

def write_post(row, md):
    slug = row['post_name']
    title = row['post_title']
    date = row['post_date'].split(' ')[0]  # YYYY-MM-DD
    is_post = row['post_type'] == 'post'

    section_dir = ROOT / 'content' / ('posts' if is_post else '')
    section_dir.mkdir(parents=True, exist_ok=True)
    out = section_dir / f'{slug}.md'

    front_matter = (
        '---\n'
        f'title: {yaml_quote(title)}\n'
        f'url: /{slug}/\n'
        f'date: {date}\n'
        'draft: false\n'
        '---\n\n'
    )
    # Strip leading/trailing <div> wrapper that pandoc emits
    md = re.sub(r'^\s*<div>\s*\n', '', md)
    md = re.sub(r'\n\s*</div>\s*$', '', md)
    # Drop empty bolded-whitespace artifacts like `** **`
    md = re.sub(r'\n\*\*\s*\*\*\s*\n', '\n', md)

    out.write_text(front_matter + md)
    return out

def main():
    csv_path = Path(__file__).parent / 'posts.csv'
    log_path = Path(__file__).parent / 'migrate.log'
    rows = list(csv.DictReader(csv_path.open()))
    ok, fail = 0, 0
    with log_path.open('w') as log:
        for i, row in enumerate(rows, 1):
            slug = row['post_name']
            try:
                html = fetch(slug)
                inner = extract_content(html)
                md = to_markdown(inner)
                out = write_post(row, md)
                ok += 1
                msg = f'[{i:3d}/{len(rows)}] OK  {row["post_type"]:4s} /{slug}/ -> {out.relative_to(ROOT)}'
            except Exception as e:
                fail += 1
                msg = f'[{i:3d}/{len(rows)}] ERR {row["post_type"]:4s} /{slug}/ : {e}'
            print(msg)
            log.write(msg + '\n')
    print(f'\nDone. {ok} ok, {fail} failed. Log: {log_path}')

if __name__ == '__main__':
    main()
