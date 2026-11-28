"""Fetch Joybuy UK Happy Hour windows and items.

Same endpoint the mobile site (m.joybuy.co.uk/marketing/happy-hour) calls when
you switch tabs. No login, cookies or signing needed.

`post` is injected so this module runs both in the Worker (workers.fetch) and
under plain CPython (urllib) for local testing. It takes (url, headers, body)
and returns the decoded JSON response.
"""
import json
import uuid
from urllib.parse import quote, urlencode

API = "https://color-api.joybuy.co.uk/"


def _headers():
    device_id = str(uuid.uuid4())
    return {
        "content-type": "application/x-www-form-urlencoded",
        "origin": "https://m.joybuy.co.uk",
        "referer": "https://m.joybuy.co.uk/",
        "user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
                      "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1",
        "jdi-country": "GB", "jdi-currency": "GBP", "jdi-lang": "en_GB",
        "jdi-default-lang": "en_GB", "jdi-site": "UK-Site",
        "x-api-platform": "H5", "x-requested-with": "XMLHttpRequest", "x-rp-client": "h5_1.0.0",
        "uuid": device_id, "x-api-device-token": device_id,
    }


async def get_page(post, tag_id=None, scroll_id=0, page_size=20):
    # Paging is by scrollId (the response's nextScrollId); "page" is ignored
    body = {
        "activityId": None, "pageSize": page_size, "page": 1, "tagId": tag_id,
        "filter": {}, "scrollId": scroll_id, "pageTypeList": ["happy-hour"], "personalized": False,
        "postCode": "SW1A 1AA", "area": "30000004_30000005_30000006_30000007",
        "uniformBizInfo": {"tenantId": 1, "buId": 405, "channelId": 0, "ua": 4},
    }
    query = urlencode({
        "functionId": "guide_launch_getActivityDetail", "appid": "joybuyM",
        "loginType": "30", "client": "H5", "clientVersion": "1.0.0",
    })
    payload = await post(API + "?" + query, _headers(), "body=" + quote(json.dumps(body)))
    if not payload.get("success"):
        raise RuntimeError(f"Joybuy API error: {payload.get('code')} {payload.get('msg')}")
    return payload.get("data") or {}


def parse_card(card):
    common = card["itemCommonView"]
    ext = common.get("extMap") or {}
    price = (card.get("itemPriceView") or {}).get("priceInfo") or {}
    # skuReserveVO lists stock/reservations for every item on the page; pick ours
    reserve = {}
    for r in json.loads(ext.get("skuReserveVO") or "[]"):
        if str(r.get("skuId")) == str(common["skuId"]):
            reserve = r
    sale = float(price.get("mainPrice") or reserve.get("realPrice") or 0)
    was = float(price.get("crossOffPrice") or reserve.get("originalPrice") or 0)
    img = (card.get("itemImageView") or {}).get("imageUrl")
    return {
        "sku_id": common["skuId"],
        "title": (card.get("itemTitleView") or {}).get("title"),
        "brand": (card.get("itemBrandView") or {}).get("brandName"),
        "price": sale,
        "was_price": was,
        "discount_pct": round(100 * (1 - sale / was)) if was else None,
        "stock": reserve.get("stockNum"),
        "reserved": reserve.get("reserveNum"),
        "in_stock": common.get("inStock"),
        "image": "https://images1.joy-sourcing.com/product/" + img if img else None,
        "url": f"https://www.joybuy.co.uk/dp/{common['skuId']}",
    }


async def fetch_window_items(post, tag_id, sleep=None):
    items, scroll_id = {}, 0
    for _ in range(20):
        data = await get_page(post, tag_id, scroll_id)
        cards = data.get("productCardList") or []
        new = [parse_card(c) for c in cards if c["itemCommonView"]["skuId"] not in items]
        items.update((it["sku_id"], it) for it in new)
        next_id = data.get("nextScrollId")
        if not new or data.get("lastSkuTag") or not next_id or next_id == scroll_id:
            break
        scroll_id = next_id
        if sleep:
            await sleep(0.3)
    return list(items.values())


async def fetch_windows(post, include_tomorrow=False, sleep=None):
    """Return [{batch_id, label, start, end, items}] with start/end as unix seconds."""
    first = await get_page(post)
    windows = []
    for tab in first["tab"]["tabData"]["tabList"]:
        if "_tomorrow" in tab["tabId"] and not include_tomorrow:
            continue
        windows.append({
            "batch_id": tab["tabId"],
            "label": tab["tabTitle"],
            "start": int(tab["ext"]["beginTime"]),
            "end": int(tab["ext"]["endTime"]),
            "items": await fetch_window_items(post, tab["tabId"], sleep),
        })
    return windows
