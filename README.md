# geo-lint

> **Status: planning (0.0.1).** This release only reserves the package name and contains no functionality yet. The first usable release is v0.1.

`geo-lint` is a deterministic linter for **AI readability**: it checks whether AI crawlers and RAG pipelines can actually read your web pages, the way `eslint` / `ruff` check code.

**GEO** stands for **Generative Engine Optimization**: making content readable and citable by generative engines such as ChatGPT search, Perplexity and Google AI Overviews. (Not geospatial.)

## Why

Pages built for human eyes often break in the AI ingestion stage:

- **Client-side rendering shells:** lightweight AI crawlers don't run JavaScript, so they only see `<div id="root"></div>`.
- **Low signal-to-noise:** navigation, cookie banners and footers drown out the main content.
- **Structure collapse:** `div`-based tables and broken heading levels are lost after HTML-to-Markdown conversion.
- **Bad RAG chunks:** fixed-size chunking cuts tables and code blocks in half, or produces chunks with no context.

All of these are front-end engineering defects that can be detected deterministically, without asking an LLM.

## Principles

- **Zero LLM cost:** no LLM API calls.
- **Deterministic:** same input, same version, same config, same output.
- **Rule-first:** every finding has a stable rule ID, a documented formula and a threshold. No opaque overall score.
- **CI/CD native:** lint local build output (`./dist/*.html`), with exit codes and JSON / SARIF output.

## Planned usage (v0.1+)

```bash
pip install geo-lint-ai

geo-lint https://example.com/pricing          # plain HTTP, no browser
geo-lint ./dist/index.html --profile strict   # lint build output in CI
geo-lint ./dist/index.html --dump-md          # see the page as an AI sees it
```

The PyPI package is `geo-lint-ai`; the command is `geo-lint`.

## Non-goals

- No AI copywriting or keyword suggestions.
- No promise that passing all checks gets you cited. `geo-lint` checks the necessary condition (AI can read the page), not brand authority.

## License

Apache License 2.0. See [LICENSE](LICENSE).
