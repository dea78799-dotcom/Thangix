# Thangix Official Website

Static, dependency-free developer portal for the Thangix programming language.

## Cloudflare Pages deployment

- Framework preset: **None**
- Root directory: `website`
- Build command: leave empty
- Build output directory: `.`
- Production branch: `main` after the website change is merged
- Expected project URL: `https://thangix.pages.dev` (only if this Pages project name is available)

The `_redirects` file provides SPA fallback for routes such as `/docs` and `/playground`.

## Local preview

Open `index.html` with a local static server from this directory, for example:

```bash
python -m http.server 8000
```

Then open `http://localhost:8000`.

## Current scope

Phase 1 delivers the responsive site shell, navigation, route pages, documentation overview, tutorial overview, standard-library catalog, release information, and a clearly marked Playground UI preview.

The Playground does **not** execute code yet. A real runner must be integrated with the actual Thangix interpreter and isolated execution limits before enabling it. No browser-side imitation is presented as the real interpreter.

## Source of truth

The compiler repository README and implemented tests are authoritative. The existing language specification file currently carries an older version label; synchronize that document before using it as the website's definitive versioned reference.
