# Project site

One self-contained page, `public/index.html` (no build step, no framework). The only outside
requests are the two Google Fonts stylesheets.

Preview: open `public/index.html` in a browser, or run `python -m http.server -d public`.

Deploy to Cloudflare Workers (static assets), from this folder, signed in to your Cloudflare
account:

```bash
npx wrangler deploy
```

The numbers in the "Measured" section come from `docs/BENCHMARK.md`. Update both together.
