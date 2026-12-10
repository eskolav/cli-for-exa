# cli-for-exa

A small command-line tool, `exa`, for searching the web and reading web pages
through the [Exa API](https://exa.ai/docs), plus a short agent skill that
tells coding agents such as Claude Code and Codex when to use it.

This is an unofficial tool and is not affiliated with Exa.

## Why

Agents can call the Exa API with raw `curl`, but then every call needs a
hand-written JSON body and returns raw JSON. `exa` owns the request shape,
the error handling and a compact text output, so an agent only has to pick a
subcommand and a few flags.

## Usage

```bash
exa search "open-source vector databases with hybrid search" -n 3
```

```bash
exa contents https://example.com/article --max-chars 2000
```

- `exa search` finds pages for a natural-language query and prints
  query-relevant excerpts by default.
- `exa contents` fetches known URLs and prints their text by default.
- `--json` prints the raw API response.
- `exa search --help` and `exa contents --help` list every flag.

Results go to stdout. Errors and a result-count and cost line go to stderr.

| Exit code | Meaning |
| --- | --- |
| `0` | Success |
| `1` | API or network failure, or `exa contents` fetched nothing |
| `2` | Usage error, or `EXA_API_KEY` missing or unusable |
| `130` | Interrupted |

## Setup

`exa` is a single Python file that uses only the standard library. The
minimum Python version is in `pyproject.toml`.

1. Copy the script to a directory on your `PATH`:

   ```bash
   install -m 755 exa ~/.local/bin/exa
   ```

2. Install the skill for the agents you use:

   ```bash
   mkdir -p ~/.claude/skills/exa && cp skill/SKILL.md ~/.claude/skills/exa/
   ```

   ```bash
   mkdir -p ~/.codex/skills/exa && cp skill/SKILL.md ~/.codex/skills/exa/
   ```

## Environment

| Variable | Purpose |
| --- | --- |
| `EXA_API_KEY` | Exa API key, created in the [Exa dashboard](https://dashboard.exa.ai/api-keys). Required. |

The key is read from the environment only. It is never printed, and it is
redacted from error messages. Make sure the variable is visible to the shell
your agent runs commands in, which may not read your interactive shell
profile.

## Architecture

- `exa` — the whole tool:
  - `build_search_body` and `build_contents_body` turn parsed arguments into
    request bodies. `/search` nests content options under `contents`;
    `/contents` takes them at the top level.
  - `format_results` renders a response as compact text.
  - `call_api` is a thin `urllib` transport. It falls back to the operating
    system's CA bundle on Python builds that ship without one.
  - `main` wires these together and maps failures to exit codes.
- `skill/SKILL.md` — the agent skill. It covers when to use each subcommand
  and the most useful flags, and points to `--help` for the rest.
- `tests/test_exa.py` — unit tests. They replace the transport, so none of
  them touches the network.
- `docs/superpowers/` — the design and the implementation plan.

## Development

```bash
uv run python -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
