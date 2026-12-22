#!/usr/bin/env python3
"""Fetch RSS/Atom feeds, tag country and topic, merge near-duplicates, write data/news.json.
Standard library only, so the workflow needs no pip install."""
import argparse, html, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

UA = "DatelineBot/1.0 (news headline aggregator; contact: you@example.com)"  # TODO: put your contact
MAX_AGE_DAYS, MAX_PER_FEED, MAX_TOTAL = 7, 40, 1500

# Country detection by name. Codes must match the ones in index.html (the C table).
GAZ = {
 "US": ["united states","u.s.","u.s.a.","american","americans","washington","white house","congress","pentagon","wall street"],
 "CA": ["canada","canadian","canadians","ottawa","toronto","quebec","ontario","british columbia","alberta"],
 "MX": ["mexico","mexican","mexicans"],
 "BR": ["brazil","brazilian","brasilia","são paulo","sao paulo","rio de janeiro"],
 "AR": ["argentina","argentine","argentinian","buenos aires"],
 "CO": ["colombia","colombian","bogota","bogotá"],
 "GB": ["britain","british","united kingdom","u.k.","uk","england","scotland","wales","london","downing street"],
 "DE": ["germany","german","germans","berlin","bundestag"],
 "FR": ["france","french","paris"],
 "NG": ["nigeria","nigerian","lagos","abuja"],
 "KE": ["kenya","kenyan","nairobi"],
 "ZA": ["south africa","south african","johannesburg","cape town","pretoria"],
 "EG": ["egypt","egyptian","cairo","suez"],
 "IN": ["india","indian","new delhi","delhi","mumbai","bengaluru"],
 "JP": ["japan","japanese","tokyo"],
 "CN": ["china","chinese","beijing","shanghai","hong kong"],
 "ID": ["indonesia","indonesian","jakarta"],
 "AE": ["united arab emirates","uae","emirati","dubai","abu dhabi"],
 "AU": ["australia","australian","sydney","melbourne","canberra"],
 "NZ": ["new zealand","auckland","wellington"],
}
GAZ_RE = {c: re.compile(r"(?<!\w)(?:%s)(?!\w)" % "|".join(re.escape(n) for n in names), re.I) for c, names in GAZ.items()}

TOPICS = {
 "Politics": "election parliament senate minister government president vote coalition law bill court treaty protest talks lawmakers",
 "Business": "economy inflation bank market markets stocks trade tariff company earnings rate rates jobs oil shares exports budget",
 "Tech": "ai artificial intelligence chip chips software tech cyber robot robots app startup data internet",
 "Sports": "match league cup goal tournament championship coach cricket football rugby olympic team squad tennis",
 "Health": "health hospital hospitals vaccine disease virus cancer doctors medical outbreak nurses patients",
 "Science": "scientists research study space nasa fossil telescope species physics discovery archaeologists",
 "Climate": "climate wildfire flood floods drought emissions renewable solar wind storm carbon heatwave",
}
TOPIC_RE = {t: re.compile(r"\b(?:%s)\b" % "|".join(w.replace(" ", r"\s") for w in ws.split()), re.I) for t, ws in TOPICS.items()}
STOP = set("a an the of to in on for and or at by with from as is are was were be after over amid says say new".split())

def local(tag): return tag.rsplit("}", 1)[-1]

def text_of(el, *names):
    for c in el:
        if local(c.tag) in names and (c.text or "").strip():
            return c.text.strip()
    return ""

def clean(s, limit=None):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:.") + "…"
    return s

def parse_date(s):
    if not s: return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try: d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def parse_feed(xml_bytes):
    root = ET.fromstring(xml_bytes)
    for it in (e for e in root.iter() if local(e.tag) in ("item", "entry")):
        link = ""
        for c in it:
            if local(c.tag) == "link":
                link = c.get("href") or (c.text or "").strip()
                if link and c.get("rel") in (None, "alternate"): break
        yield {
            "title": clean(text_of(it, "title")),
            "url": link,
            "snippet": clean(text_of(it, "description", "summary", "content"), 220),
            "date": parse_date(text_of(it, "pubDate", "published", "updated", "date")),
            "cats": " ".join(clean(c.text or "") for c in it if local(c.tag) == "category"),
        }

def fetch(feed):
    try:
        req = Request(feed["url"], headers={"User-Agent": UA})
        with urlopen(req, timeout=20) as r:
            items = list(parse_feed(r.read()))[:MAX_PER_FEED]
        return feed, items
    except Exception as e:
        print(f"WARN {feed['name']}: {e}", file=sys.stderr)
        return feed, []

def story_country(title, snippet, home):
    for text in (title, snippet):
        best = None
        for code, rx in GAZ_RE.items():
            ms = list(rx.finditer(text))
            if ms:
                key = (-len(ms), ms[0].start())
                if best is None or key < best[0]: best = (key, code)
        if best: return best[1], "text"
    return home, "publisher"

def topic_of(text, default):
    scores = {t: len(rx.findall(text)) for t, rx in TOPIC_RE.items()}
    t, n = max(scores.items(), key=lambda kv: kv[1])
    return t if n else (default or "General")

def tokens(t): return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 2}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feeds", default="feeds.json")
    ap.add_argument("--out", default="data/news.json")
    ap.add_argument("--min", type=int, default=20, help="fail if fewer articles than this")
    a = ap.parse_args()
    feeds = json.load(open(a.feeds, encoding="utf-8"))
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_AGE_DAYS)

    rows, seen_urls = [], set()
    with ThreadPoolExecutor(8) as ex:
        for feed, items in ex.map(fetch, feeds):
            for it in items:
                if not it["title"] or not it["url"] or it["url"] in seen_urls: continue
                d = it["date"] or now
                if d < cutoff or d > now + timedelta(hours=1): continue
                cc, geo = story_country(it["title"], it["snippet"], feed.get("country"))
                if cc not in GAZ: continue
                seen_urls.add(it["url"])
                rows.append({"cc": cc, "topic": topic_of(f'{it["title"]} {it["snippet"]} {it["cats"]}', feed.get("topic")),
                             "title": it["title"], "source": feed["name"], "published": d.isoformat(timespec="minutes"),
                             "url": it["url"], "snippet": it["snippet"], "geo": geo, "_t": tokens(it["title"])})

    # Merge near-duplicate headlines (word overlap), keeping the oldest report as the lead.
    rows.sort(key=lambda r: r["published"])
    clusters = []
    for r in rows:
        for c in clusters:
            lead = c[0]
            if lead["cc"] == r["cc"] and r["_t"] and lead["_t"]:
                j = len(r["_t"] & lead["_t"]) / len(r["_t"] | lead["_t"])
                if j >= 0.6:
                    c.append(r); break
        else:
            clusters.append([r])
    out = []
    for c in clusters:
        lead = dict(c[0]); lead["also"] = len({x["source"] for x in c} - {lead["source"]})
        lead.pop("_t"); out.append(lead)
    out.sort(key=lambda r: r["published"], reverse=True)
    out = out[:MAX_TOTAL]

    if len(out) < a.min:
        sys.exit(f"Only {len(out)} articles (minimum {a.min}); not writing output so the last good site stays live.")
    json.dump({"generated": now.isoformat(timespec="minutes"), "articles": out},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Wrote {len(out)} articles from {len(feeds)} feeds to {a.out}")

if __name__ == "__main__":
    main()
