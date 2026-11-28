"""Joybuy Happy Hour deal alerts.

Cron: fetch today's Happy Hour windows, ask a Workers AI model which consumables
are exceptionally cheap, email any that are.

Manual run (for testing): GET /run with "Authorization: Bearer <RUN_TOKEN>".
  /run?mode=fetch  only fetch and return the items (no AI, no email)
  /run?mode=check  fetch + AI, return the verdict without emailing
  /run             full run, including the email
  add &tomorrow=1 to include tomorrow's windows too
"""
import asyncio
import json
import time
import traceback

from js import Object
from pyodide.ffi import to_js as _to_js
from workers import Response, WorkerEntrypoint, fetch

import email_body
import evaluate
import joybuy


def to_js(obj):
    return _to_js(obj, dict_converter=Object.fromEntries)


async def post(url, headers, body):
    resp = await fetch(url, method="POST", headers=headers, body=body)
    text = await resp.text()
    if resp.status != 200:
        raise RuntimeError(f"HTTP {resp.status} from {url}: {text[:200]}")
    return json.loads(text)


async def run(env, mode="full", include_tomorrow=False):
    windows = await joybuy.fetch_windows(post, include_tomorrow, sleep=asyncio.sleep)
    # Only windows that haven't finished yet
    windows = [w for w in windows if w["end"] > time.time()]
    summary = {"windows": [{"label": w["label"], "items": len(w["items"])} for w in windows]}
    print(f"Fetched {summary['windows']}")
    if mode == "fetch":
        return {**summary, "data": windows}
    if not any(w["items"] for w in windows):
        return {**summary, "deals": []}

    waiting = int(env.WAITING_THRESHOLD or 0) or None
    deals = await evaluate.find_deals(windows, env.AI, env.MODEL, float(env.THRESHOLD), waiting)
    print(f"Flagged {len(deals)}: {json.dumps(deals, ensure_ascii=False)}")
    result = {**summary, "deals": deals}
    built = email_body.build_email(deals, windows)
    if mode == "check" or not built:
        return result

    subject, text, html = built
    # Raw JS binding + explicit JS object; verified working when deployed. (Local
    # `wrangler dev` can't send these: its simulator throws "Result should have
    # type object not function" - use ?mode=check locally.)
    email = getattr(env.EMAIL, "_binding", env.EMAIL)
    sent = await email.send(to_js({
        "to": env.ALERT_TO,
        "from": {"email": env.ALERT_FROM, "name": "Joybuy Deal Alerts"},
        "subject": subject,
        "text": text,
        "html": html,
    }))
    print(f"Emailed {env.ALERT_TO}: {getattr(sent, 'messageId', sent)}")
    return {**result, "emailed": env.ALERT_TO}


class Default(WorkerEntrypoint):
    async def scheduled(self, controller, env, ctx):
        await run(self.env)

    async def fetch(self, request):
        token = getattr(self.env, "RUN_TOKEN", None)
        auth = request.headers.get("authorization") or ""
        if not token or auth != f"Bearer {token}" or "/run" not in request.url:
            return Response("Not found", status=404)
        mode = "full"
        for m in ("fetch", "check"):
            if f"mode={m}" in request.url:
                mode = m
        try:
            result = await run(self.env, mode, include_tomorrow="tomorrow=1" in request.url)
        except Exception as e:  # surface the error to the caller while testing
            traceback.print_exc()
            return Response.json({"error": f"{type(e).__name__}: {e}"}, status=500)
        return Response.json(result)
