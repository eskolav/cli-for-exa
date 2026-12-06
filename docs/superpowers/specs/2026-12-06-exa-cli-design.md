# exa CLI + thin skill — design

Date: 2026-12-06

## Intent

Give Claude Code and Codex a cheap, reliable way to search the web and fetch
page content through the Exa API. The agents are the primary users; the same
command also works by hand in a terminal.

## Goals

- One command, `exa`, covering Exa's `POST /search` and `POST /contents`.
- Output that is compact enough to drop straight into an agent's context.
- The agent never hand-writes a JSON request body for normal use.
- One short skill that tells the agent when to use the command; details come
  from `exa --help`.

## Non-goals

- Streaming, `outputSchema` / structured output, `systemPrompt`,
  `additionalQueries`, the Agent API, any other Exa endpoint.
- The official SDKs or any third-party dependency.
- Changing Claude Code or Codex permission settings (see "Left to decide").

## Anti-goals

- The API key must never be printed, logged, or echoed in an error message.
- No silent fallback to another search provider.

## Approaches considered

1. **Skill files only** (Exa's official curl-based `exa-search` and
   `exa-contents` skills). No code, but ~22 kB of skill text in context, raw
   JSON responses, hand-written request bodies with a nesting trap
   (`contents.*` on `/search`, top level on `/contents`), and a permission
   prompt per distinct curl command.
2. **CLI only.** Solves the mechanics, but the agent does not know the tool
   exists or when to prefer it.
3. **CLI + thin skill — chosen.** The CLI owns request shape, errors and
   output; a ~30-line skill owns "when and how to reach for it". Works the
   same in Claude Code, Codex and a terminal.

Exa's hosted MCP server was dropped: it adds tool schemas to every session and
was not what was asked for.

## The CLI

Single Python file, standard library only (`urllib`, `argparse`, `json`),
compatible with Python 3.9+, shebang `#!/usr/bin/env python3`, installed as
`~/.local/bin/exa` (already on `PATH`; no existing `exa` command).

Auth: `x-api-key` header, value read from `EXA_API_KEY` in the environment.

### `exa search <query>`

| Flag | Request field | Default |
| --- | --- | --- |
| `-n, --num N` | `numResults` | 5 |
| `--type auto\|lite\|deep-lite\|deep` | `type` | `auto` |
| `--category C` | `category` | — |
| `--include-domain D` (repeatable) | `includeDomains` | — |
| `--exclude-domain D` (repeatable) | `excludeDomains` | — |
| `--after DATE`, `--before DATE` | `startPublishedDate`, `endPublishedDate` | — |
| `--location CC` | `userLocation` | — |
| `--highlights` / `--text` / `--summary` / `--no-contents` | `contents.*` | `--highlights` |
| `--max-chars N` | `contents.text.maxCharacters` or `contents.highlights.maxCharacters` | — |
| `--max-age HOURS` | `contents.maxAgeHours` | — |

### `exa contents <url>...`

| Flag | Request field | Default |
| --- | --- | --- |
| `--text` / `--highlights` / `--summary` | top-level `text` / `highlights` / `summary` | `--text` |
| `--query Q` | `highlights.query` or `summary.query` | — |
| `--max-chars N` | `text.maxCharacters` (`0` = unlimited) | 10000 |
| `--max-age HOURS` | `maxAgeHours` | — |
| `--subpages N`, `--subpage-target T` (repeatable) | `subpages`, `subpageTarget` | — |
| `--links N` | `extras.links` | — |

### Shared

- `--json` prints the raw API response instead of the compact form.
- `--extra '<json>'` deep-merges a JSON object into the request body, as an
  escape hatch for rarely used fields, so the agent never falls back to curl.
- `--timeout SECONDS` (default 60).

### Output

Compact plain text on stdout, one block per result:

```text
1. Page title
   https://example.com/page
   2026-11-30 · Author Name
   > first highlight …
   > second highlight …
```

With `--text` or `--summary` the excerpt lines are replaced by the text or
summary body. A one-line footer with result count and `costDollars.total` goes
to stderr so stdout stays pipeable.

### Errors and exit codes

- `2` — usage error or `EXA_API_KEY` missing (message names the variable).
- `1` — HTTP or network failure: status code plus the API's error message.
- `contents`: per-URL failures from `statuses` are listed on stderr; exit `0`
  if at least one URL succeeded, `1` if all failed or nothing came back.
- `130` — interrupted with Ctrl-C.

### Added during implementation

- TLS: the python.org macOS Python ships without CA certificates, so the CLI
  falls back to the operating system's bundle. Verification stays on.
- A key containing whitespace or non-ASCII characters is rejected with exit
  `2` before any request, and the key is redacted from every error message.
- A response the formatter cannot read gives
  `exa: unexpected response shape; retry with --json`, exit `1`.
- `--timeout` accepts at most 600 seconds.

## The skill

One `SKILL.md` named `exa`, about 30 lines: when to use `exa search` versus
`exa contents`, the defaults, the two or three flags that matter most, and a
pointer to `exa --help`. Identical copies in `~/.claude/skills/exa/` and
`~/.codex/skills/exa/`.

## Testing

- Unit tests with `unittest`, no network: request-body construction for both
  subcommands (including the `contents` nesting difference), output
  formatting, exit codes.
- One live smoke test per subcommand against the real API (a fraction of a
  cent in total).

## Where things live

The script, the skill, the tests and this document live in this repository;
the installed files are `~/.local/bin/exa` and the two skill folders.

## Calls made by the builder (not decided by the user)

- Python standard library rather than bash + curl + jq or an SDK.
- Defaults: 5 results, `auto`, highlights for search; text capped at 10 000
  characters for contents.
- `--extra` escape hatch.
- Skill name `exa`; copies rather than a symlink between the two agents.

## Left to decide

- Whether each agent's shell sees `EXA_API_KEY`; verified by running `exa`
  from that agent once.
- An allow rule such as `Bash(exa:*)` would remove permission prompts but also
  lets an agent spend Exa credits unprompted. Left out unless asked for.
