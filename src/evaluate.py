"""Ask a Workers AI model which Happy Hour items are exceptional consumable deals."""
import asyncio
import json

from js import Object
from pyodide.ffi import to_js as _to_js

import prompt

CHUNK = 15


def to_js(obj):
    return _to_js(obj, dict_converter=Object.fromEntries)


def _reply_text(result):
    """Workers AI returns either {response: ...} or OpenAI-style {choices: [...]}."""
    if "choices" in result:
        return result["choices"][0]["message"].get("content") or ""
    resp = result.get("response")
    return resp if isinstance(resp, str) else json.dumps(resp)


async def _judge_chunk(ai, model, chunk):
    result = await ai.run(model, to_js({
        "messages": [{"role": "system", "content": prompt.SYSTEM},
                     {"role": "user", "content": prompt.user_message(chunk)}],
        "max_tokens": 12000,
    }))
    # The workers SDK usually converts the result to a dict already; raw JS proxies need to_py()
    if hasattr(result, "to_py"):
        result = result.to_py()
    return prompt.parse_reply(_reply_text(result))


async def find_deals(windows, ai, model, threshold=0.4, waiting_threshold=None):
    """Return [{sku_id, typical_uk_price_gbp}] for flagged consumables (see prompt.is_deal)."""
    items = {}
    for w in windows:
        for it in w["items"]:
            items.setdefault(it["sku_id"], it)
    items = list(items.values())
    chunks = [items[i:i + CHUNK] for i in range(0, len(items), CHUNK)]
    results = await asyncio.gather(*(_judge_chunk(ai, model, c) for c in chunks), return_exceptions=True)

    verdicts, failed = {}, 0
    for r in results:
        if isinstance(r, Exception):
            failed += 1
            print(f"Chunk failed: {type(r).__name__}: {r}")
        else:
            verdicts.update(r)
    if failed == len(chunks):
        raise RuntimeError("Every Workers AI call failed")
    print(f"Judged {len(verdicts)}/{len(items)} items with {model}")

    return [
        {"sku_id": it["sku_id"], "typical_uk_price_gbp": float(verdicts[it["sku_id"]]["typical_uk_price_gbp"])}
        for it in items
        if it["sku_id"] in verdicts
        and prompt.is_deal(it, verdicts[it["sku_id"]], threshold, waiting_threshold)
    ]
