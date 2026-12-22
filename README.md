# WP2Astro Migration Engine

An original offline content-migration prototype based on the practical problems encountered when moving WordPress sites to Astro. Synthetic examples only; no client backup, code, credentials or assets.

## Architecture

```mermaid
flowchart LR
  A[Authorized WXR export] --> B[Bounded XML parser]
  B --> C[Published post and page filter]
  C --> D[Slug allocator and HTML allowlist]
  D --> E[Astro JSON staging]
  D --> F[Redirect and media inventory]
  E --> G[Reviewed Astro routes]
```

Python 3.10+, standard library only.

```bash
python migrate.py fixtures/demo.xml ./staged
python -m unittest discover -s tests -v
```

The engine writes a fresh directory with `entries.json` and `migration-report.json`. Published posts/pages become deterministic slug-based records; duplicate slugs are allocated distinct identifiers. Drafts and password-protected posts/pages are excluded. HTML is reduced to an allowlist; active content and unsafe URL schemes are removed. Media references and proposed redirects are inventoried, not downloaded or applied.

The example Astro route in `examples/astro/` is integration source: copy it to your Astro project and copy the generated entries file to `src/data/entries.json`. Review content before using `set:html`; the lightweight allowlist is not a comprehensive production sanitizer. Adapt language, layouts and routes to the site. Astro build is not part of this repository's CI.

## Scope and limitations

This is a content staging tool, not a 1:1 theme migration engine. It does not recreate plugins, shortcodes, authors, multilingual relationships, WooCommerce, database exports, media binaries or URL deployment rules. Use local, authorized WXR exports; review all images, links, HTML, redirects and layouts before publishing. No network calls. The input has a 20 MiB cap. The tool rejects DTD declarations and refuses to overwrite an existing export. WXR 1.2 is the supported format.

Tests cover slug collisions, publication status, HTML filtering, media tracking, unsafe URL schemes, output lifecycle and DTD rejection.
