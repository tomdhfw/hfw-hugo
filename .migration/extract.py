#!/usr/bin/env python3
"""Extract clean main-content HTML from a rendered WP/Elementor page.

Usage: extract.py <html_file>

Pipeline:
  1. Find <body class="page-id-NNNN ..."> or postid-NNNN, then <div class="elementor elementor-NNNN">.
  2. Drop chrome sections (nav menu, footer, newsletter, copyright, etc.).
  3. For every section with multiple Elementor columns, replace the section's
     internal structure with `<div class="hfw-grid hfw-grid-N">` + per-column
     `<div class="hfw-cell">` wrappers. CSS turns these into a responsive
     CSS Grid in Hugo.
  4. Drop other chrome inside (nav widgets, social icons, icon lists).
  5. Unwrap layout divs/sections so pandoc emits clean Markdown — but
     preserve the `hfw-grid` / `hfw-cell` wrappers (and their classes).
  6. Strip presentational attributes.
  7. Rewrite localhost URLs to site-relative paths.
  8. Print resulting HTML to stdout for pandoc.
"""
import re
import sys
from bs4 import BeautifulSoup

CHROME_CLASS_HINTS = (
    'elementor-nav-menu', 'elementor-menu-toggle', 'elementor-widget-nav-menu',
    'elementor-social-icons', 'elementor-icon-list', 'connectbutton',
)
PRESERVED_CLASSES = ('hfw-grid', 'hfw-grid-2', 'hfw-grid-3', 'hfw-grid-4',
                     'hfw-grid-6', 'hfw-cell')

FOOTER_MARKERS = (
    '© Copyright', 'Privacy Policy', 'Website by Alloire',
    'connect@humanfirstworks', 'Give an Email',
    '650-701-7049', 'B-Corp-Logo',
)
HEADER_MARKERS = (
    'Who We Are Our Mission Our Values',
    'HFW-Logo-Stroke',
)


def is_chrome(tag):
    """Heuristic: tag belongs to header/footer chrome we don't want in content."""
    classes = tag.get('class') or []
    cls_str = ' '.join(classes)
    return any(hint in cls_str for hint in CHROME_CLASS_HINTS)


_COL_CLASS_RE = re.compile(r'\belementor-col-\d+\b')


def detect_columns(section, soup):
    """Find direct-content Elementor columns inside a section.

    Returns a list of <div class="elementor-column ..."> tags, or [] if the
    section isn't a multi-column layout. We only consider the first
    elementor-container under the section so we don't recurse into nested
    sections that have their own column layouts.
    """
    container = section.find('div', class_='elementor-container', recursive=True)
    if not container:
        return []
    cols = container.find_all('div', class_=_COL_CLASS_RE, recursive=False)
    return cols


def grid_class_for(n):
    """Cap unusual column counts at 4 for layout safety."""
    if n >= 5:
        return 'hfw-grid-4'
    return f'hfw-grid-{n}'


def cell_has_content(col):
    """A column is 'content-bearing' if it has visible text or an image.

    Elementor sometimes uses empty col-33 padding columns to center content
    visually; those would otherwise be wrapped as empty grid cells and
    cramp the content cell into 1/N width."""
    text = ' '.join(col.stripped_strings)
    if len(text.strip()) >= 12:
        return True
    if col.find('img'):
        return True
    return False


def wrap_multicol_sections(wrapper, soup):
    """For each remaining section with 2+ columns, replace the section's
    inner structure with a hfw-grid wrapper around hfw-cell divs — but
    only when at least 2 columns carry real content. Sections that use
    columns only as centering padding fall back to single-column flow."""
    for section in list(wrapper.find_all('section', recursive=False)):
        cols = detect_columns(section, soup)
        if len(cols) < 2:
            continue
        content_cols = [c for c in cols if cell_has_content(c)]
        if len(content_cols) < 2:
            # Empty padding columns dominate — unwrap padding, keep content
            # inline so it gets the full content width on the page.
            continue
        grid_div = soup.new_tag('div')
        grid_div['class'] = ['hfw-grid', grid_class_for(len(content_cols))]
        for col in content_cols:
            cell = soup.new_tag('div')
            cell['class'] = ['hfw-cell']
            for child in list(col.children):
                cell.append(child.extract())
            grid_div.append(cell)
        section.replace_with(grid_div)


def main(path):
    with open(path, encoding='utf-8') as f:
        soup = BeautifulSoup(f.read(), 'html.parser')

    body = soup.body
    if not body:
        sys.exit("no <body>")
    body_classes = ' '.join(body.get('class', []))
    m = re.search(r'(?:page-id|postid)-(\d+)', body_classes)
    if not m:
        sys.exit("no page-id/postid-NNNN on <body>")
    pid = m.group(1)
    wrapper = soup.find('div', class_=f'elementor-{pid}')
    if not wrapper:
        sys.exit(f"no elementor-{pid} wrapper")

    # 1. Drop header/footer sections by content marker, BEFORE chrome strip
    for section in list(wrapper.find_all('section', recursive=False)):
        text = ' '.join(section.stripped_strings)
        section_html = str(section)
        if any(mk in text for mk in FOOTER_MARKERS + HEADER_MARKERS):
            section.decompose()
        elif any(mk in section_html for mk in HEADER_MARKERS):
            section.decompose()

    # 2. Wrap multi-column sections in hfw-grid (BEFORE chrome strip, so
    #    columns are still distinguishable structurally)
    wrap_multicol_sections(wrapper, soup)

    # 3. Strip scripts, styles, and chrome widgets
    for tag in wrapper.find_all(['script', 'style', 'nav', 'header', 'footer']):
        tag.decompose()
    for tag in list(wrapper.find_all(True)):
        if tag.attrs is None:
            continue
        if is_chrome(tag):
            tag.decompose()

    # 4. Drop sections that became empty after chrome removal
    for section in list(wrapper.find_all('section', recursive=False)):
        if not ' '.join(section.stripped_strings).strip():
            section.decompose()

    # 5. Unwrap layout divs/sections — but preserve hfw-grid / hfw-cell
    for tag in list(wrapper.find_all(['div', 'section', 'article', 'aside', 'span'])):
        if tag.attrs is None:
            continue
        classes = tag.get('class') or []
        if any(c in PRESERVED_CLASSES for c in classes):
            continue
        tag.unwrap()

    # Re-parse to consolidate newly-adjacent text nodes
    wrapper = BeautifulSoup(str(wrapper), 'html.parser')

    # 6. Strip presentational attrs (but keep `class` on hfw-* wrappers)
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
    html = html.replace('http://localhost:8080/', '/')
    print(html)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(f"usage: {sys.argv[0]} <html_file>")
    main(sys.argv[1])
