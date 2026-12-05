#!/usr/bin/env python3
"""Build feed.xml (RSS 2.0) from the updates list in index.html.
Every <li> in <ol class="updates"> (the open list and the older one) becomes an item; each gets a stable
id="u-YYYYMMDD-HHMM" (added to index.html if missing) for its permalink. The same items go into the
"liveBlogUpdate" list of the JSON-LD on the front page.
Every item in "Op de radar" (<ul class="radar kaarten">) becomes a feed item too, without a line in the
updates list: its guid holds the item's date, so a changed fact (a new date) shows up as new in a reader.
Usage: python3 -I feed.py   (bump.py runs it too)"""
import email.utils, html, json, re
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

d = Path(__file__).resolve().parent.parent / "site"
page = d / "index.html"
t = page.read_text(encoding="utf-8")

OPEN = 5   # the newest five stay open; the rest go into <details class="oud">
MAIN, OLD = '<ol class="updates" aria-labelledby="updates">', '<ol class="updates oud">'


def span(marker):
    """Where the list after marker starts and ends, or None."""
    if marker not in t:
        return None
    a = t.index(marker) + len(marker)
    return a, t.index("</ol>", a)


def top_items(ol):
    """The top-level <li> items (nested <ul><li> stay inside their parent)."""
    items, depth, start = [], 0, None
    for m in re.finditer(r"<(/?)(li|ul|ol)\b[^>]*>", ol):
        closing, tag = m.group(1), m.group(2)
        if tag == "li" and not closing and depth == 0:
            start = m.start()
        if tag in ("ul", "ol"):
            depth += -1 if closing else 1
        if tag == "li" and closing and depth == 0 and start is not None:
            items.append(ol[start:m.end()])
            start = None
    return items


main = span(MAIN)
old = span(OLD)
lis = top_items(t[main[0]:main[1]]) + (top_items(t[old[0]:old[1]]) if old else [])

done, entries = [], []
for li in lis:
    when = re.search(r'<time datetime="([^"]+)">([^<]*)</time>', li)
    iso, label = when.group(1), when.group(2)
    dt = datetime.fromisoformat(iso if "T" in iso else iso + "T12:00+02:00")
    uid = "u-" + dt.strftime("%Y%m%d-%H%M")
    if not re.match(r'<li id="', li):
        li = li.replace("<li>", f'<li id="{uid}">', 1)
    else:
        uid = re.match(r'<li id="([^"]+)"', li).group(1)
    body = re.sub(r"^<li[^>]*>\s*<time[^>]*>[^<]*</time>\s*", "", li)
    body = re.sub(r"</li>$", "", body).strip()
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body))).strip()
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    title = f"{label} · {first[:110] + ('…' if len(first) > 110 else '')}"
    body = body.replace('href="#', 'href="https://crisus.nl/#')
    entries.append((uid, title, dt, body))
    done.append(li)


def block(items, indent):
    return "".join(f"\n{indent}{li}" for li in items) + f"\n{indent[:-2]}"


if old:   # write the later list first, so the earlier offsets stay valid
    t = t[:old[0]] + block(done[OPEN:], "      ") + t[old[1]:]
    t = t[:main[0]] + block(done[:OPEN], "    ") + t[main[1]:]
else:
    t = t[:main[0]] + block(done, "    ") + t[main[1]:]

# The same updates as "liveBlogUpdate" in the JSON-LD (headline, time and permalink; the text stays in the page).
updates = [{"@type": "BlogPosting", "headline": title.split(" · ", 1)[1], "datePublished": dt.isoformat(),
            "url": f"https://crisus.nl/#{uid}"} for uid, title, dt, body in entries]
ld = "\n".join("    " + json.dumps(u, ensure_ascii=False) + ("," if i < len(updates) - 1 else "")
               for i, u in enumerate(updates))
t, n = re.subn(r'"liveBlogUpdate": \[.*?\n  \]', lambda m: f'"liveBlogUpdate": [\n{ld}\n  ]', t, count=1, flags=re.S)
assert n == 1, "no liveBlogUpdate list in the JSON-LD"
json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', t, re.S).group(1))
page.write_text(t, encoding="utf-8")

def x(s): return html.escape(s, quote=False)

# The radar: one feed item per item, dated at the time in its <time datetime>, or at 10:00 when that holds only a day.
# (guid, permalink or not, link, title, time, body)
feed = [(f"https://crisus.nl/#{uid}", True, f"https://crisus.nl/#{uid}", title, dt, body) for uid, title, dt, body in entries]
radar = re.search(r'  <ul class="radar kaarten">\n(.*?)  </ul>\n', t, re.S)
for item in re.findall(r"    <li\b[^>]*>.*?\n    </li>\n", radar.group(1), re.S) if radar else []:
    ident = re.search(r'<li\b[^>]*\bid="([^"]+)"', item)
    head = re.search(r'<h3><a href="#[^"]*"[^>]*>(.*?)</a>\s*<time datetime="(\d{4}-\d\d-\d\d(?:T\d\d:\d\d[+-]\d\d:\d\d)?)">([^<]+)</time></h3>', item, re.S)
    stand = re.search(r'<p class="stand"><span class="pill[^"]*">([^<]+)</span>(.*?)</p>', item, re.S)
    if not (ident and head and stand):
        continue   # radar.py names what is missing
    name = html.unescape(re.sub(r"<[^>]+>", "", head.group(1)))
    action = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", stand.group(2)))).strip()
    state = stand.group(1).strip() + (f", {action}" if action else "")
    if "T" in head.group(2):   # the round wrote the time of the change
        dt = datetime.fromisoformat(head.group(2))
    else:                      # only a day: 10:00, as every item had before the times came
        dt = datetime.fromisoformat(head.group(2)).replace(hour=10, tzinfo=ZoneInfo("Europe/Amsterdam"))
    body = re.sub(r"\s*</li>\s*$", "", item[item.index("</h3>") + 5:]).strip()
    body = re.sub(r"\n\s+", "\n", body).replace('href="#', 'href="https://crisus.nl/#')
    feed.append((f"crisus.nl:radar:{ident.group(1)}:{head.group(2)}", False, f"https://crisus.nl/#{ident.group(1)}",
                 f"{head.group(3)} · Op de radar: {name} ({state})", dt, body))
feed.sort(key=lambda e: e[4], reverse=True)   # stable: an update and a radar item of one day keep their order

# The feed is as new as the page: the "laatst bijgewerkt" stamp, or the newest item when that is later.
stamp = re.search(r'<time datetime="([^"]+)">laatst bijgewerkt', t)
newest = max([e[4] for e in feed] + ([datetime.fromisoformat(stamp.group(1))] if stamp else []))
out = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', "<channel>",
       f"  <title>{x(re.search(r'<title>(.*?)</title>', t).group(1))}</title>",
       "  <link>https://crisus.nl/</link>",
       '  <atom:link href="https://crisus.nl/feed.xml" rel="self" type="application/rss+xml"/>',
       "  <description>De updates van crisus.nl: satire, maar de feiten kloppen.</description>",
       "  <language>nl</language>",
       f"  <lastBuildDate>{email.utils.format_datetime(newest)}</lastBuildDate>"]
for guid, permalink, link, title, dt, body in feed:
    out += ["  <item>",
            f"    <title>{x(title)}</title>",
            f"    <link>{link}</link>",
            f'    <guid isPermaLink="{str(permalink).lower()}">{x(guid)}</guid>',
            f"    <pubDate>{email.utils.format_datetime(dt)}</pubDate>",
            f"    <description><![CDATA[{body}]]></description>",
            "  </item>"]
out += ["</channel>", "</rss>", ""]
(d / "feed.xml").write_text("\n".join(out), encoding="utf-8")
print(f"feed.xml: {len(entries)} updates and {len(feed) - len(entries)} radar items, as of {newest.isoformat()}")
