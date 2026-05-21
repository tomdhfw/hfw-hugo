#!/usr/bin/env python3
"""For each page in content/ (NOT content/posts/), refetch its HTML from
the WP staging at localhost:8080 and detect the hero background image —
the first <section> after the header that has an inline background-image.
Inject `hero_image:` into the page's front matter.

Idempotent: skips pages that already have hero_image set.
"""
import re
import sys
import urllib.request
from pathlib import Path

from bs4 import BeautifulSoup

ROOT = Path(__file__).parent.parent  # ~/hfw-hugo
CONTENT = ROOT / 'content'
BASE_URL = 'http://localhost:8080'

# These body-class markers help us skip the page's chrome and find the
# real first hero. Mirror of migrate.py's filters.
HEADER_TEXT_MARKERS = ('Who We Are Our Mission Our Values',)
HEADER_HTML_MARKERS = ('HFW-Logo-Stroke',)


def fetch(slug):
    url = f'{BASE_URL}/{slug}/'
    req = urllib.request.Request(url, headers={'User-Agent': 'hfw-hero-detect/1.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode('utf-8', errors='replace')


def detect_hero(html):
    """Return the first hero-style background image URL on the page, or None."""
    soup = BeautifulSoup(html, 'html.parser')
    body = soup.body
    if not body:
        return None
    body_classes = ' '.join(body.get('class', []))
    m = re.search(r'(?:page-id|postid)-(\d+)', body_classes)
    if not m:
        return None
    pid = m.group(1)
    wrapper = soup.find('div', class_=f'elementor-{pid}')
    if not wrapper:
        return None

    # Look for background-image URLs in the page's <style> blocks scoped
    # to this wrapper. The first section's bg is the hero on this site.
    style_text = ''
    for s in soup.find_all('style'):
        style_text += s.get_text() + '\n'

    # Walk top-level sections in document order; for each, find a matching
    # CSS rule with the section's data-id and pull the background-image URL.
    for section in wrapper.find_all('section', recursive=False):
        text = ' '.join(section.stripped_strings)
        section_html = str(section)
        if any(m in text for m in HEADER_TEXT_MARKERS):
            continue
        if any(m in section_html for m in HEADER_HTML_MARKERS):
            continue

        data_id = section.get('data-id')
        if not data_id:
            continue
        # Match: .elementor-NNNN .elementor-element.elementor-element-DATAID { ... background-image:url("X") ...}
        pat = re.compile(
            r'\.elementor-element-' + re.escape(data_id)
            + r'[^{]*\{[^}]*background-image:\s*url\(["\']?([^"\')]+)["\']?\)',
            re.DOTALL,
        )
        match = pat.search(style_text)
        if match:
            url = match.group(1)
            # Strip localhost prefix so we end up with site-relative paths
            url = url.replace(f'{BASE_URL}/', '/')
            # WP-era /wp-content/uploads/ → site-local /uploads/ (lookbehind
            # skips third-party URLs whose hostname character precedes the slash).
            url = re.sub(r'(?<!\w)/wp-content/uploads/', '/uploads/', url)
            return url
    return None


def front_matter_has_hero(md_text):
    return bool(re.search(r'^hero_image:', md_text, re.MULTILINE))


def inject_hero(md_path, hero_url):
    text = md_path.read_text()
    if front_matter_has_hero(text):
        return False
    # Insert before the closing --- of the YAML front matter
    new_text, n = re.subn(
        r'(^---\n(?:.*\n)*?)(---\n)',
        rf'\1hero_image: {hero_url}\n\2',
        text,
        count=1,
    )
    if n == 0:
        return False
    md_path.write_text(new_text)
    return True


def main():
    # Pages only (skip posts and _index files)
    pages = sorted(p for p in CONTENT.glob('*.md') if not p.name.startswith('_'))
    print(f'Scanning {len(pages)} pages...')
    hits, skips, fails = 0, 0, 0
    for p in pages:
        slug = p.stem
        try:
            html = fetch(slug)
            hero = detect_hero(html)
            if hero:
                if inject_hero(p, hero):
                    hits += 1
                    print(f'  + {slug}: {hero}')
                else:
                    skips += 1
                    print(f'  = {slug}: already has hero_image (skipped)')
            else:
                skips += 1
                print(f'  - {slug}: no hero detected')
        except Exception as e:
            fails += 1
            print(f'  ! {slug}: {e}')
    print(f'\nDone. {hits} injected, {skips} skipped, {fails} failed.')


if __name__ == '__main__':
    main()
