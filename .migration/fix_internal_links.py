#!/usr/bin/env python3
"""Find dangling internal links in content/ and propose PDF replacements.

The WP→Hugo migration left a number of links of the form `](/some-slug/)`
that on the original WordPress site were landing pages redirecting to a
PDF in /wp-content/uploads/. None of these slugs resolve to a Hugo page,
so they 404. The matching PDFs are usually still in static/.

This script:
  1. Scans content/ for internal page-style links and classifies them
     as resolvable or dangling.
  2. For each dangling slug, looks for the best-matching PDF in
     static/wp-content/uploads/ by Jaccard token similarity.
  3. Prints a proposal split into confident matches, weak matches
     (below the threshold — review needed), and no-match.
  4. With --apply, rewrites the confident matches in place.

Usage:
  python3 .migration/fix_internal_links.py                # dry run
  python3 .migration/fix_internal_links.py --apply        # rewrite
  python3 .migration/fix_internal_links.py --min-score 0.6
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent.parent
CONTENT_DIR = REPO_ROOT / "content"
STATIC_DIR = REPO_ROOT / "static"

LINK_RE = re.compile(r"\]\((/[a-z0-9][a-z0-9/\-]*/)\)")
URL_FM_RE = re.compile(r"^url:\s*(.+?)\s*$", re.MULTILINE)

# Tokens that shouldn't influence similarity (too common across slugs/filenames).
STOPWORDS = {
    "the", "a", "an", "of", "for", "to", "and", "with", "in", "on", "by",
    "hfw", "human", "first", "works",
}


def known_slugs() -> set[str]:
    """All slugs that resolve to a Hugo page, via filename or `url:` front matter."""
    slugs: set[str] = set()
    for md in CONTENT_DIR.rglob("*.md"):
        rel = md.relative_to(CONTENT_DIR).with_suffix("")
        parts = list(rel.parts)
        if parts and parts[-1] in {"_index", "index"}:
            parts.pop()
        if parts:
            slugs.add("/" + "/".join(parts) + "/")
        try:
            text = md.read_text(encoding="utf-8")
        except OSError:
            continue
        for m in URL_FM_RE.finditer(text):
            url = m.group(1).strip().strip('"').strip("'")
            if url.startswith("/"):
                if not url.endswith("/"):
                    url += "/"
                slugs.add(url)
    return slugs


def collect_links() -> dict[str, list[tuple[Path, int]]]:
    """Map every internal page-style link → [(file, line), ...]."""
    by_slug: dict[str, list[tuple[Path, int]]] = defaultdict(list)
    for md in CONTENT_DIR.rglob("*.md"):
        for i, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
            for m in LINK_RE.finditer(line):
                by_slug[m.group(1)].append((md, i))
    return by_slug


def tokenize(text: str) -> set[str]:
    text = re.sub(r"\.pdf$", "", text.lower())
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return {t for t in text.split() if len(t) > 1 and t not in STOPWORDS}


def jaccard(slug: str, pdf: Path) -> float:
    a, b = tokenize(slug), tokenize(pdf.name)
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def pdf_url(pdf: Path) -> str:
    rel = pdf.relative_to(STATIC_DIR)
    return "/" + "/".join(quote(p) for p in rel.parts)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--apply", action="store_true",
                        help="rewrite confident matches in place (default: dry run)")
    parser.add_argument("--min-score", type=float, default=0.5,
                        help="Jaccard similarity threshold for a confident match (default 0.5)")
    args = parser.parse_args()

    valid = known_slugs()
    all_links = collect_links()
    dangling = {s: locs for s, locs in all_links.items() if s not in valid}

    pdfs = sorted(STATIC_DIR.glob("wp-content/uploads/**/*.pdf"))

    print(f"Scanned {len(all_links)} unique internal slugs — {len(dangling)} dangling.", file=sys.stderr)
    print(f"Indexed {len(pdfs)} PDFs in static/wp-content/uploads/.\n", file=sys.stderr)

    confident: list[tuple[str, Path, float, list[tuple[Path, int]]]] = []
    weak: list[tuple[str, list[tuple[Path, float]], list[tuple[Path, int]]]] = []
    no_match: list[tuple[str, list[tuple[Path, int]]]] = []

    for slug, locs in sorted(dangling.items()):
        ranked = sorted(((p, jaccard(slug, p)) for p in pdfs),
                        key=lambda x: x[1], reverse=True)
        if ranked and ranked[0][1] >= args.min_score:
            confident.append((slug, ranked[0][0], ranked[0][1], locs))
        else:
            candidates = [(p, s) for p, s in ranked[:3] if s > 0]
            if candidates:
                weak.append((slug, candidates, locs))
            else:
                no_match.append((slug, locs))

    def loc_summary(locs: list[tuple[Path, int]]) -> str:
        files = sorted({str(l[0].relative_to(REPO_ROOT)) for l in locs})
        head = ", ".join(files[:3])
        more = f" (+{len(files) - 3} more)" if len(files) > 3 else ""
        return head + more

    print(f"=== CONFIDENT (score ≥ {args.min_score}) — {len(confident)} ===")
    for slug, pdf, sc, locs in confident:
        print(f"  {slug}")
        print(f"    → {pdf_url(pdf)}  (score {sc:.2f})")
        print(f"    in: {loc_summary(locs)}")
    print()

    print(f"=== WEAK (below threshold) — {len(weak)} ===")
    for slug, cands, locs in weak:
        print(f"  {slug}")
        for pdf, sc in cands:
            print(f"    ? {pdf_url(pdf)}  (score {sc:.2f})")
        print(f"    in: {loc_summary(locs)}")
    print()

    print(f"=== NO MATCH — {len(no_match)} ===")
    for slug, locs in no_match:
        print(f"  {slug}  in: {loc_summary(locs)}")
    print()

    if not args.apply:
        print("Dry run. Re-run with --apply to rewrite the CONFIDENT matches.", file=sys.stderr)
        return 0

    changes = 0
    for slug, pdf, _, locs in confident:
        new_url = pdf_url(pdf)
        needle = f"]({slug})"
        replacement = f"]({new_url})"
        for path in {l[0] for l in locs}:
            text = path.read_text(encoding="utf-8")
            new_text = text.replace(needle, replacement)
            if new_text != text:
                path.write_text(new_text, encoding="utf-8")
                changes += 1
                print(f"  {path.relative_to(REPO_ROOT)}: {slug} → {new_url}", file=sys.stderr)
    print(f"\nRewrote {changes} file(s).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
