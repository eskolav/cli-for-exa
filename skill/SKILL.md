---
name: exa
description: Search the web and read web pages with the local `exa` command (Exa API). Use when a task needs current information from the web, sources on a topic (pages, papers, news, companies, people), or the clean text of one or more known URLs.
---

# exa

`exa` is a command on `PATH` that calls the Exa API. It prints compact text
meant to be read as-is. Errors and a result-count and cost line go to stderr.
Each call costs a small amount of money, so prefer one well-phrased call over
several vague ones.

## Find pages: `exa search`

```bash
exa search "open-source vector databases that support hybrid search"
```

- Write the query as a full description of the page you want, not keywords.
- Default output is 5 results with query-relevant excerpts, which is usually
  enough to answer or to pick which URL to read in full.
- `-n N` changes the number of results (1-100).
- `--include-domain D`, `--exclude-domain D`, `--after DATE`, `--before DATE`
  and `--category news|company|people|publication|"personal site"|"financial report"`
  narrow the results.
- `--text --max-chars N` returns page text instead of excerpts;
  `--no-contents` returns titles and URLs only.
- `--type deep` runs slower multi-step research for comparison or synthesis
  questions; `--type lite` is fastest.

## Read known URLs: `exa contents`

```bash
exa contents https://example.com/article https://example.com/other
```

- Default output is page text, capped at 10000 characters per URL. Raise the
  cap with `--max-chars N`; `--max-chars 0` removes it.
- `--highlights --query "what matters"` returns only the relevant excerpts,
  which is cheaper to read than the full text.
- `--max-age 0` forces a fresh crawl for pages that change often.
- `--subpages N --subpage-target TERM` also reads linked subpages.

## Notes

- `--json` prints the raw API response for scripting.
- Exit codes: `0` ok, `1` API or network failure, `2` usage error or
  `EXA_API_KEY` missing from the environment. On `2` for a missing key, tell
  the user; do not look for the key yourself.
- `exa contents` exits `1` when no URL could be fetched. When only some fail
  it exits `0` and names the failed URLs on stderr.
- `exa search --help` and `exa contents --help` list every flag.
