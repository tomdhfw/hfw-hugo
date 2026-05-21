#!/usr/bin/env python3
"""Batch-migrate WP pages+posts from local staging into Hugo content/.

Pipeline per row in posts.csv:
  1. Fetch http://localhost:8080/<slug>/ HTML
  2. Extract main content via the same logic as extract.py (imported)
  3. Convert HTML -> GFM Markdown via pandoc subprocess
  4. Post-process: rewrite pandoc fenced divs (`::: {.hfw-grid .hfw-grid-3}`)
     back to raw HTML so Hugo's goldmark renders them as actual <div> elements
  5. Write content/<slug>.md (pages) or content/hfw-blog/<slug>.md (posts)
     with Hugo front matter (title, url, date, draft)
"""
import csv
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import extract  # sibling module

ROOT = Path(__file__).parent.parent
BASE_URL = 'http://localhost:8080'
PRESERVED_CLASSES = set(extract.PRESERVED_CLASSES)


def fetch(slug):
    url = f'{BASE_URL}/{slug}/'
    req = urllib.request.Request(url, headers={'User-Agent': 'hfw-migrator/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', errors='replace')


def extract_content(html):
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
        wrapper = body

    # Same pipeline as extract.py:main, applied to a parsed soup.
    for section in list(wrapper.find_all('section', recursive=False)):
        text = ' '.join(section.stripped_strings)
        section_html = str(section)
        if any(mk in text for mk in extract.FOOTER_MARKERS + extract.HEADER_MARKERS):
            section.decompose()
        elif any(mk in section_html for mk in extract.HEADER_MARKERS):
            section.decompose()

    extract.wrap_multicol_sections(wrapper, soup)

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
        classes = tag.get('class') or []
        if any(c in PRESERVED_CLASSES for c in classes):
            continue
        tag.unwrap()

    wrapper = BeautifulSoup(str(wrapper), 'html.parser')

    for tag in wrapper.find_all(True):
        classes = tag.get('class') or []
        keep_class = any(c in PRESERVED_CLASSES for c in classes)
        for attr in ('id', 'style', 'role', 'tabindex',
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
        if not keep_class and 'class' in tag.attrs:
            del tag.attrs['class']

    html = wrapper.decode()
    html = html.replace(f'{BASE_URL}/', '/')
    # WP-era /wp-content/uploads/ assets now live at /uploads/ on the site.
    # Negative lookbehind on \w skips third-party URLs like
    # https://thetealteam.com/wp-content/uploads/... where the leading
    # slash is preceded by a hostname character.
    html = re.sub(r'(?<!\w)/wp-content/uploads/', '/uploads/', html)
    return html


def to_markdown(html):
    r = subprocess.run(
        ['pandoc', '-f', 'html', '-t', 'gfm', '--wrap=preserve'],
        input=html, capture_output=True, text=True, timeout=30,
    )
    if r.returncode != 0:
        raise RuntimeError(f'pandoc failed: {r.stderr}')
    return r.stdout


def fenced_divs_to_html(md):
    """Convert pandoc's fenced-div syntax for hfw-* classes back to raw HTML.

    pandoc emits:
        ::: {.hfw-grid .hfw-grid-3}
        ::: {.hfw-cell}
        content
        :::
        ...
        :::

    Hugo goldmark doesn't render fenced divs as HTML; rewrite them to
    plain <div class="..."> blocks that goldmark passes through (unsafe HTML
    is enabled in hugo.toml).

    Strategy: walk the markdown line by line, tracking a stack of div opens
    so closing `:::` lines map to `</div>` correctly. Only hfw-* fences are
    converted; any non-hfw fenced divs would have been stripped by
    extract.py's class filter anyway, but we play it safe and leave
    unfamiliar ones alone.
    """
    out = []
    stack = []  # True = a div we emitted, False = unfamiliar fence we left alone
    for line in md.split('\n'):
        m_open = re.match(r'^(:::+)\s*\{([^}]+)\}\s*$', line)
        m_close = re.match(r'^:::+\s*$', line)
        if m_open:
            classes = re.findall(r'\.([\w-]+)', m_open.group(2))
            hfw_classes = [c for c in classes if c.startswith('hfw-')]
            if hfw_classes:
                out.append(f'<div class="{" ".join(hfw_classes)}">')
                stack.append(True)
            else:
                out.append(line)
                stack.append(False)
        elif m_close and stack:
            emitted = stack.pop()
            out.append('</div>' if emitted else line)
        else:
            out.append(line)
    return '\n'.join(out)


def yaml_quote(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def write_post(row, md):
    slug = row['post_name']
    title = row['post_title']
    date = row['post_date'].split(' ')[0]
    is_post = row['post_type'] == 'post'

    if is_post:
        section_dir = ROOT / 'content' / 'hfw-blog'
    else:
        section_dir = ROOT / 'content'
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
    md = re.sub(r'^\s*<div>\s*\n', '', md)
    md = re.sub(r'\n\s*</div>\s*$', '', md)
    md = re.sub(r'\n\*\*\s*\*\*\s*\n', '\n', md)

    # Strip trailing orphan headings. Elementor often ended pages with a
    # heading-only CTA section ('# Our Approach', etc.); the chrome strip
    # leaves the heading text but loses its button/link, so it shows up as
    # dead text at the bottom of every affected page.
    lines = md.rstrip().split('\n')
    while lines:
        last = lines[-1].rstrip()
        if last == '' or re.match(r'^#{1,6}\s+\S', last):
            lines.pop()
        else:
            break
    md = '\n'.join(lines) + '\n'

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
                md = fenced_divs_to_html(md)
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
