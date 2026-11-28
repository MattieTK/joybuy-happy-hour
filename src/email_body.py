"""Build the alert email for flagged deals."""
from datetime import datetime, timedelta, timezone
from html import escape


def uk_time(ts):
    # UK is UTC+1 from the last Sunday of March to the last Sunday of October
    utc = datetime.fromtimestamp(ts, timezone.utc)

    def last_sunday(month):
        d = datetime(utc.year, month + 1, 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
        return d - timedelta(days=(d.weekday() + 1) % 7)

    bst = last_sunday(3) <= utc < last_sunday(10)
    return utc + timedelta(hours=1 if bst else 0)


def build_email(deals, windows):
    """deals: [{sku_id, typical_uk_price_gbp}]. Returns (subject, text, html), or None."""
    by_sku = {}
    for w in windows:
        for it in w["items"]:
            by_sku[it["sku_id"]] = (w, it)

    rows = []
    for d in deals:
        if d["sku_id"] not in by_sku:
            continue
        w, it = by_sku[d["sku_id"]]
        rows.append((uk_time(w["start"]), w, it, d))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return None

    first = rows[0]
    subject = (f"Joybuy Happy Hour: {first[2]['title'][:60]} £{first[2]['price']:.2f}"
               + (f" (+{len(rows) - 1} more)" if len(rows) > 1 else ""))

    text_parts, html_parts = [], []
    for start, w, it, d in rows:
        hour = start.hour % 12 or 12
        when = f"{start:%a} {start.day} {start:%b}, {hour}{'pm' if start.hour >= 12 else 'am'}"
        stock = it["stock"] if it["stock"] is not None else "?"
        waiting = it["reserved"] if it["reserved"] is not None else "?"
        typical = d["typical_uk_price_gbp"]
        pct = round(100 * it["price"] / typical) if typical else 0
        contested = (f"Most contested today: {waiting} waiting for {stock} available "
                     f"({it['reserved'] / it['stock']:.1f} per item)" if d.get("contested") else "")
        text_parts.append(
            f"{it['title']}\n"
            f"  £{it['price']:.2f} at {when} (Joybuy 'was' £{it['was_price']:.2f})\n"
            + (f"  Usually about £{typical:.2f} in UK shops, so this is {pct}% of that (AI estimate)\n"
               if typical else "")
            + (f"  {contested}\n" if contested else f"  {stock} available, {waiting} people waiting\n")
            + f"  {it['url']}\n")
        typical_html = (f'Usually about <b>£{typical:.2f}</b> in UK shops &middot; {pct}% of that '
                        f'<span style="color:#888">(AI estimate)</span><br>' if typical else "")
        stock_html = (f'<b style="color:#B8433F">{escape(contested)}</b>' if contested else
                      f'<span style="color:#888;font-size:12px">{stock} available &middot; '
                      f'{waiting} people waiting</span>')
        img = (f'<img src="{escape(it["image"])}" width="96" height="96" '
               f'style="border-radius:8px;object-fit:cover" alt="">' if it["image"] else "")
        html_parts.append(f"""
<tr><td style="padding:12px 12px 12px 0;vertical-align:top">{img}</td>
<td style="padding:12px 0;vertical-align:top;font-family:sans-serif;font-size:14px;color:#1a1a1a">
  <a href="{escape(it['url'])}" style="font-size:16px;font-weight:600;color:#1a1a1a">{escape(it['title'])}</a><br>
  <span style="font-size:20px;font-weight:700;color:#4843B8">£{it['price']:.2f}</span>
  &nbsp;at <b>{escape(when)}</b>
  &nbsp;<span style="color:#888;text-decoration:line-through">£{it['was_price']:.2f}</span><br>
  {typical_html}
  {stock_html}
</td></tr>""")

    text = ("Exceptional Joybuy Happy Hour deals today. Buy in the app or at joybuy.co.uk "
            "when the window opens; stock is tiny and it's one per customer.\n\n" + "\n".join(text_parts))
    html = (f'<div style="font-family:sans-serif;font-size:14px;color:#1a1a1a">'
            f'<p>Exceptional Joybuy Happy Hour deals today. Buy in the app or at joybuy.co.uk '
            f'when the window opens; stock is tiny and it\'s one per customer.</p>'
            f'<table cellpadding="0" cellspacing="0">{"".join(html_parts)}</table></div>')
    return subject, text, html
