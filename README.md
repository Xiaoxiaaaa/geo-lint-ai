# geo-lint

> **Status: v0.1 in development (`0.1.0.dev0`, not yet on PyPI).** The static rule set,
> terminal / JSON output and the `--dump-*` views work. `--render`, SARIF, `geo-lint diff`
> and inline suppression arrive in v0.2. See [RFC-0001](docs/rfc-0001-geo-lint.md).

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
- **Deterministic:** same input, same version, same config, same output (byte-identical JSON).
- **Rule-first:** every finding has a stable rule ID, a documented formula and a threshold. No opaque overall score.
- **CI/CD native:** lint local build output (`./dist/*.html`), with exit codes and JSON output.

## Install (from source, until the first release)

```bash
git clone https://github.com/Xiaoxiaaaa/geo-lint-ai && cd geo-lint-ai
pip install -e .
```

The PyPI package will be `geo-lint-ai`; the command is `geo-lint`. Python 3.10+.

## Usage

```bash
geo-lint https://example.com/pricing          # plain HTTP, no browser; also checks robots.txt / llms.txt
geo-lint ./dist/index.html --profile strict   # lint build output in CI
geo-lint 'dist/**/*.html' --site-url https://example.com --site-root dist
geo-lint ./dist/index.html --dump-md          # see the page as an AI sees it
geo-lint ./dist/docs/api.html --dump-chunks   # see the simulated RAG chunks
curl -s localhost:3000/docs | geo-lint - -f json -o report.json
geo-lint --explain W003                       # what a rule checks and how to fix it
```

```text
geo-lint 0.1.0.dev0 · profile=rag-512 · encoding=o200k_base

tests/fixtures/div_grid_table.html
  W003  md-table-collapsed   Table retention 0.50 < 0.85 (1 of 2 tables lost in Markdown): aria-pseudo-table
        └─ L18  main > div.pricing-matrix[role=grid]   reasons: aria-pseudo-table

  Metrics  Tokens 64/68 · Tables 1/2 · Chunks 1 · FactDensity 7.8

✖ 1 problem (0 errors, 1 warnings, 0 info) · 1 target · 436ms
```

Targets can be URLs, files, globs, directories (all `*.html` below) or `-` for stdin.

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | No diagnostic at or above `--fail-on` (default `error`) |
| `1` | At least one diagnostic at or above `--fail-on` |
| `2` | Runtime problem: bad arguments or config, missing file, network failure |

The `strict` profile turns every warning into an error.

## Rules

| ID | Name | Checks |
| --- | --- | --- |
| `E002` | `robots-block-search` | robots.txt blocks an AI search crawler (OAI-SearchBot, Claude-SearchBot, PerplexityBot, ...) or Googlebot / Bingbot |
| `E003` | `fetch-blocked` | the fetch got a non-2xx status or a WAF challenge page (content rules are skipped) |
| `W000` | `input-truncated` | the response exceeded 10 MiB |
| `W001` | `suspected-csr-shell` | almost no main content and an empty SPA mount point (`#root`, `#__next`, ...) |
| `W002` | `low-snr` | main content is under 25% of the visible text |
| `W003` | `md-table-collapsed` | tables that do not survive HTML-to-Markdown conversion |
| `W004` | `heading-hierarchy-skip` | no H1, skipped heading levels, empty headings |
| `W005` | `rag-broken-structure` | 512-token chunks that cut a code block or table in half |
| `W006` | `rag-orphan-chunk` | chunks with no heading that open with "It / This / 它 / 该 ..." |
| `W008` | `rag-low-integrity` | aggregate chunk-integrity gate for CI |
| `I001` | `missing-llms-txt` | no valid `/llms.txt` |
| `I002` | `low-fact-density` | few numbers, prices, dates per 100 tokens |
| `I003` | `robots-block-training` | robots.txt blocks training crawlers (GPTBot, CCBot, ...) — informational |

`E001` and `W007` (JavaScript rendering loss) need `--render` and arrive in v0.2. Formulas, thresholds and fixes: [docs/rules.md](docs/rules.md), or `geo-lint --list-rules` / `--explain RULE`.

Preflight rules (`E002`, `I001`, `I003`) run for URLs, and for local files when you pass `--site-url`. Even when a rule does not fire, its metrics (SNR, table retention, chunk integrity, ...) are in the JSON report, so you can track trends.

## Configuration

Profiles: `rag-512` (default), `long-context` (2048-token chunks), `strict`. Settings live in `.geolint.toml` or `[tool.geolint]` in `pyproject.toml`, found by walking up from the current directory; CLI flags override them. Unknown keys are errors. See [docs/geolint.example.toml](docs/geolint.example.toml).

```toml
[geolint]
profile = "strict"

[rules]
ignore = ["I001", "rag-orphan-chunk"]

[rules.severity]
W004 = "error"
```

## Tokenizer and offline use

Token counts use tiktoken's `o200k_base` encoding, which ships inside the package, so linting local files needs no network at all. The file is generated from OpenAI's Apache-2.0 `gpt-oss` tokenizer by `scripts/build_encoding.py`, which checks that the result is byte-identical to the official tiktoken file (RFC section 12.3). `cl100k_base` is not bundled: run `geo-lint setup --encoding cl100k_base` once to cache it.

## Architecture

![geo-lint architecture: fetchers feed a pure core that parses, extracts, tokenizes, chunks and runs rules; reporters render the result](docs/architecture.svg)

Fetchers do all the I/O. The core turns bytes and config into a report with no network access, so its JSON output is deterministic. Reporters only render that report.

## Non-goals

- No AI copywriting or keyword suggestions.
- No single "GEO score".
- No promise that passing all checks gets you cited. `geo-lint` checks the necessary condition (AI can read the page), not brand authority.

## Development

```bash
pip install -e ".[dev]"
pytest                              # offline; `pytest -m network` compares with tiktoken's own download
pytest --update-snapshots           # after an intended change to report output
ruff check src tests scripts && mypy src
python scripts/gen_rules_doc.py     # regenerate docs/rules.md after changing a rule's text
```

## Third-party notices

`src/geolint_ai/data/tiktoken/o200k_base.tiktoken` is converted from the `tokenizer.json` of [openai/gpt-oss-20b](https://huggingface.co/openai/gpt-oss-20b) (Apache License 2.0). See the `NOTICE` and `LICENSE-gpt-oss` files in that directory. The split pattern and special tokens come from [tiktoken](https://github.com/openai/tiktoken) (MIT).

## License

Apache License 2.0. See [LICENSE](LICENSE).
