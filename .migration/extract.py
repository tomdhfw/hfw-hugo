#!/usr/bin/env python3
"""Extract clean main-content HTML from a rendered WP/Elementor page.

Usage: extract.py <html_file>

Steps:
  1. Find <body class="page-id-NNNN ...">.
  2. Find <div class="elementor elementor-NNNN"> (the page's Elementor wrapper).
  3. Drop chrome: <nav> menus, <header>, <footer>, scripts, styles, hidden els.
  4. Strip class/id/style/data-* attrs so pandoc emits plain markdown
     (otherwise it wraps every div in `::: {.class}` fenced blocks).
  5. Print cleaned inner HTML to stdout for pandoc.
"""
import re
import sys
from bs4 import BeautifulSoup

CHROME_CLASS_HINTS = (
    'elementor-nav-menu', 'elementor-menu-toggle', 'elementor-widget-nav-menu',
    'elementor-social-icons', 'elementor-icon-list', 'connectbutton',
)

def is_chrome(tag):
    """Heuristic: tag belongs to header/footer chrome we don't want in content."""
    classes = tag.get('class') or []
    cls_str = ' '.join(classes)
    return any(hint in cls_str for hint in CHROME_CLASS_HINTS)

def main(path):
    with open(path, encoding='utf-8') as f:
        soup = BeautifulSoup(f.read(), 'html.parser')

    body = soup.body
    if not body:
        sys.exit("no <body>")

    m = re.search(r'page-id-(\d+)', ' '.join(body.get('class', [])))
    if not m:
        sys.exit("no page-id-NNNN on <body>")
    pid = m.group(1)

    wrapper = soup.find('div', class_=f'elementor-{pid}')
    if not wrapper:
        sys.exit(f"no elementor-{pid} wrapper")

    # 1. Drop sections that are header/footer chrome on this site, BEFORE
    # stripping inner chrome (otherwise markers like "© Copyright" or the
    # contact email get stripped first and the section looks like content).
    FOOTER_MARKERS = (
        '© Copyright', 'Privacy Policy', 'Website by Alloire',
        'connect@humanfirstworks', 'Give an Email',
        '650-701-7049', 'B-Corp-Logo',
    )
    HEADER_MARKERS = (
        'Who We Are Our Mission Our Values',
        'HFW-Logo-Stroke',  # img src marker for the header logo
    )
    for section in list(wrapper.find_all('section', recursive=False)):
        text = ' '.join(section.stripped_strings)
        section_html = str(section)
        if any(m in text for m in FOOTER_MARKERS + HEADER_MARKERS):
            section.decompose()
        elif any(m in section_html for m in HEADER_MARKERS):
            section.decompose()

    # 2. NOW drop scripts, styles, and inner chrome (nav, social icons, etc.)
    for tag in wrapper.find_all(['script', 'style', 'nav', 'header', 'footer']):
        tag.decompose()
    for tag in list(wrapper.find_all(True)):
        if tag.attrs is None:
            continue
        if is_chrome(tag):
            tag.decompose()

    # 3. Drop sections that became empty after chrome removal
    for section in list(wrapper.find_all('section', recursive=False)):
        if not ' '.join(section.stripped_strings).strip():
            section.decompose()

    # 2. Unwrap all <div> and <section> — Elementor's layout boxes are noise;
    # PaperMod handles layout. Keep semantic tags (h1-h6, p, ul, ol, li, img, a).
    for tag in list(wrapper.find_all(['div', 'section', 'article', 'aside', 'span'])):
        if tag.attrs is None:
            continue
        tag.unwrap()

    # Re-parse to collapse newly-adjacent text nodes
    wrapper = BeautifulSoup(str(wrapper), 'html.parser')

    # 2b. Drop empty headings (Elementor sometimes outputs invisible h1s for animations)
    for h in wrapper.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
        if not h.get_text(strip=True):
            h.decompose()

    # 3. Strip presentational attrs so pandoc emits clean markdown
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

    # Rewrite localhost URLs to site-relative paths
    html = wrapper.decode()
    html = html.replace('http://localhost:8080/', '/')
    print(html)

if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} <html_file>")
    main(sys.argv[1])
