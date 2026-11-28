"""Prompt and decision rule shared by the Worker and the eval."""
import json
import re

SYSTEM = """You are a UK retail pricing expert helping a shopper spot rare bargains.

For each product you are given, work out two things:

1. consumable: true if the product gets used up - food, drink, alcohol, toiletries,
   skincare and makeup, vitamins and supplements, cleaning and household supplies
   (toilet roll, washing up liquid, etc.), pet food and cat litter, medical
   consumables. false for durable goods - appliances, electronics, furniture, tools,
   toys, clothing, bags, kitchenware, decorations, pet toys.

2. typical_uk_price_gbp: the typical lowest price, in pounds, that this exact product
   in this exact size or pack count normally sells for at mainstream UK retailers
   (Tesco, Sainsbury's, Asda, Morrisons, Aldi, Amazon UK, Boots, Superdrug, B&M, and
   Asian supermarkets for Asian brands) - the regular shelf price or common
   multibuy price, not a one-off clearance. Use your own knowledge of UK prices. Do
   not use the sale price you are given as an anchor. Give your best single number
   even when unsure.

Reply with JSON only, no other text, in exactly this shape:
{"items": [{"sku_id": "...", "consumable": true, "typical_uk_price_gbp": 4.5}]}
Include every product you were given, in the same order."""


def user_message(items):
    lines = [json.dumps({"sku_id": it["sku_id"], "product": it["title"]}, ensure_ascii=False)
             for it in items]
    return "Products:\n" + "\n".join(lines)


def parse_reply(text):
    """Pull the JSON object out of a model reply; tolerate code fences and preamble."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    data = json.loads(text[start:end + 1])
    return {str(r["sku_id"]): r for r in data.get("items", [])}


def is_deal(item, verdict, threshold=0.5, waiting_threshold=None, max_of_was=0.5):
    """Consumable and priced <= threshold x the model's typical UK price.

    With waiting_threshold, a consumable that many shoppers have set a reminder for
    also counts - real bargains attract hundreds, ordinary items a handful.

    Either way, the Happy Hour price must be under max_of_was x Joybuy's own 'was'
    price: the model's typical price can be inflated (e.g. £4.20 skewers flagged
    against a guessed £12 when Joybuy normally sells them for £6).
    """
    if not verdict.get("consumable"):
        return False
    was = float(item.get("was_price") or 0)
    if was > 0 and item["price"] >= max_of_was * was:
        return False
    typical = float(verdict.get("typical_uk_price_gbp") or 0)
    if typical > 0 and item["price"] <= threshold * typical:
        return True
    return bool(waiting_threshold) and (item.get("reserved") or 0) >= waiting_threshold


def most_contested(items, min_waiting=20, max_of_was=0.5):
    """The item with the most people waiting per unit of stock, or None.

    Only items with more than min_waiting waiting, known non-zero stock, and a price
    under max_of_was x Joybuy's 'was' price count. Consumable or not.
    """
    candidates = [
        it for it in items
        if (it.get("reserved") or 0) > min_waiting
        and (it.get("stock") or 0) > 0
        and (it.get("was_price") or 0) > 0
        and it["price"] < max_of_was * it["was_price"]
    ]
    return max(candidates, key=lambda it: it["reserved"] / it["stock"], default=None)
