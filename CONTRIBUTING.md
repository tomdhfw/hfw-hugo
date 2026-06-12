# Contributing

Welcome! This repo is the live source of **humanfirstworks.com**. The most important thing to know:

> **Pushing to `main` deploys straight to production.** Vercel builds and ships every commit on `main` with no review step in between. For that reason, **never commit or push directly to `main`** — all changes go through a pull request, even small ones.

This isn't enforced by branch protection (free-plan limitation), so it works on convention. Please stick to it.

## Workflow

1. **Branch off `main`:**

   ```
   git checkout main && git pull
   git checkout -b <short-description>   # e.g. fix-team-page-photos
   ```

2. **Make your changes and check them locally** with `hugo server` (see below).

3. **Open a pull request** against `main`. A sentence or two on what changed and why is enough; screenshots are appreciated for visual changes.

4. **Check the Vercel preview.** Every PR automatically gets its own preview deployment — the Vercel bot comments the URL on the PR. Click through the pages you touched and make sure they look right. This is the closest thing we have to a staging environment, so use it.

5. **Wait for review.** Tom (@tomdhfw) reviews and merges. Merging to `main` is the production release — there is no separate deploy step.

## Local setup

```
git clone <repo-url>
cd hfw-hugo
git submodule update --init --recursive   # pulls the PaperMod theme — required
hugo server                               # http://127.0.0.1:1313
```

You need [Hugo](https://gohugo.io/) installed locally. Production pins Hugo **0.161.1** (see `vercel.json`); staying close to that version avoids "works on my machine" template surprises.

There's no package.json, linter, or test suite — this is a pure Hugo site. Your check is: `hugo server` renders cleanly, and `hugo --gc --minify` builds without errors.

> Tip: if rendered output looks stale or wrong locally, delete the `public/` directory and rebuild — `hugo server` doesn't always clean up after a previous `hugo` build.

## Things that bite people

These are the repo-specific gotchas. Fuller detail lives in [CLAUDE.md](CLAUDE.md), which is worth reading once even if you're not using Claude Code.

- **Don't rename content files or change slugs without checking `url:` front matter.** Many pages preserve their original WordPress permalinks via `url:`; renaming things can silently break inbound links and SEO.
- **Don't strip `hfw-grid*` / `hfw-cell` divs from Markdown bodies.** They look like leftover HTML cruft but they recreate the old Elementor column layouts and are styled by `assets/css/extended/07-hfw-grid.css`.
- **Don't edit files inside `themes/PaperMod`.** It's a git submodule tracking the upstream theme. To change theme behavior, add an override file of the same path under `layouts/` — and keep overrides minimal.
- **CSS lives in `assets/css/extended/`** in numbered files (`01-…` to `12-…`); the prefix is the load order. New sections get the next number. The HFW palette and theme tokens are in `02-hfw-theme.css`.
- **Images go in `static/wp-content/uploads/`** — yes, the WordPress-style path is intentional, so migrated `<img>` references keep resolving.
- **`.migration/` is the WordPress→Hugo import pipeline.** You almost certainly don't need to touch it; treat it as read-only unless re-running the migration is explicitly the task.

## Questions

When in doubt, open a draft PR early and ask — it's much easier to discuss a change with a Vercel preview link attached.
