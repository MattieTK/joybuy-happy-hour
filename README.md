# joybuy-happy-hour

A Cloudflare Python Worker that watches [Joybuy UK Happy Hour](https://m.joybuy.co.uk/marketing/happy-hour)
and emails you when a consumable is exceptionally cheap.

Every day at 16:30 UTC it:

1. Fetches today's Happy Hour windows and their items from Joybuy's mobile-site API (`src/joybuy.py`).
2. Asks a Workers AI model whether each item is a consumable and what it normally costs at UK
   retailers (`src/evaluate.py`, `src/prompt.py`).
3. Flags a consumable when the Happy Hour price is at or below `THRESHOLD` × that typical price, or when at
   least `WAITING_THRESHOLD` shoppers are waiting for it, and emails the flagged items (`src/email_body.py`).

Deployed at `https://joybuy-happy-hour.tk.workers.dev`.

## Layout

| File | What it does |
|---|---|
| `src/entry.py` | `scheduled` (cron) and `fetch` (manual `/run`) handlers |
| `src/joybuy.py` | Joybuy API client: windows, paging, card parsing |
| `src/evaluate.py` | Runs the model over items in chunks of 15 and applies the decision rule |
| `src/prompt.py` | System prompt, reply parsing, `is_deal` and `most_contested` rules |
| `src/email_body.py` | Subject, plain-text and HTML email |

## Config

Bindings live in `wrangler.jsonc`:

- `AI` is Workers AI. `MODEL` selects the model.
- `EMAIL` is a Send Email binding. Mail goes from `ALERT_FROM` to `ALERT_TO`.
- `THRESHOLD` and `WAITING_THRESHOLD` tune what counts as a deal.
- `RUN_TOKEN` (secret) protects the manual `/run` endpoint.

## Develop and deploy

Requires [uv](https://docs.astral.sh/uv/).

```sh
uv sync
cp .dev.vars.example .dev.vars
uv run pywrangler dev        # local; email sending doesn't work locally, use ?mode=check
uv run pywrangler deploy
uv run pywrangler secret put RUN_TOKEN
```

Manual runs:

```sh
curl -H "Authorization: Bearer $RUN_TOKEN" "https://joybuy-happy-hour.tk.workers.dev/run?mode=fetch"  # fetch only
curl -H "Authorization: Bearer $RUN_TOKEN" "https://joybuy-happy-hour.tk.workers.dev/run?mode=check"  # fetch + AI, no email
curl -H "Authorization: Bearer $RUN_TOKEN" "https://joybuy-happy-hour.tk.workers.dev/run"             # full run
# add &tomorrow=1 (or ?tomorrow=1) to include tomorrow's windows
```
