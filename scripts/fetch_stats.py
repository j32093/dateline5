#!/usr/bin/env python3
"""Fetch country statistics from public APIs and write data/stats.json. Standard library only; no API keys.

Sources, in priority order for each figure:
  1. World Bank Indicators API (World Development Indicators, CC BY 4.0)
  2. IMF DataMapper API (World Economic Outlook): fills economic gaps
  3. REST Countries v3.1: capital, currency, and a population fallback
A source that fails is skipped (and reported in the log), so one outage never blanks the whole file."""
import argparse, json, os, sys, time
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen

WB_BASE = os.environ.get("WB_BASE", "https://api.worldbank.org/v2")
IMF_BASE = os.environ.get("IMF_BASE", "https://www.imf.org/external/datamapper/api/v1")
RC_BASE = os.environ.get("RC_BASE", "https://restcountries.com/v3.1")
UA = "Mozilla/5.0 (compatible; DatelineBot/1.0; contact: you@example.com)"  # TODO: put your contact
WB_IND = {"pop": "SP.POP.TOTL", "gdp": "NY.GDP.MKTP.CD", "pc": "NY.GDP.PCAP.CD",
          "gr": "NY.GDP.MKTP.KD.ZG", "un": "SL.UEM.TOTL.ZS", "inf": "FP.CPI.TOTL.ZG"}
IMF_IND = {"gdp": ("NGDPD", 1e9), "pc": ("NGDPDPC", 1), "gr": ("NGDP_RPCH", 1), "inf": ("PCPIPCH", 1), "un": ("LUR", 1)}
NOW = datetime.now(timezone.utc)

def get(url, tries=3):
    for i in range(tries):
        try:
            with urlopen(Request(url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=40) as r:
                return json.load(r)
        except Exception as e:
            if i == tries - 1: raise
            print(f"  retry {i+1}: {url} ({e})", file=sys.stderr); time.sleep(2 * (i + 1))

def paged(url):
    rows, page = [], 1
    while True:
        j = get(f"{url}{'&' if '?' in url else '?'}format=json&per_page=1000&page={page}")
        if not isinstance(j, list) or len(j) < 2:
            raise RuntimeError(f"unexpected response: {str(j)[:160]}")
        rows += j[1] or []
        if page >= int(j[0].get("pages", 1)): return rows
        page += 1; time.sleep(0.3)

# ---- 1. World Bank ----
def wb_rows(code):
    try:
        return paged(f"{WB_BASE}/country/all/indicator/{code}?mrnev=1")          # most recent non-empty value
    except Exception as e:
        print(f"  worldbank {code}: mrnev query failed ({e}); trying a year range", file=sys.stderr)
        best = {}
        for r in paged(f"{WB_BASE}/country/all/indicator/{code}?date={NOW.year-6}:{NOW.year}"):
            k = r.get("countryiso3code")
            if k and r.get("value") is not None and (k not in best or str(r["date"]) > str(best[k]["date"])): best[k] = r
        return list(best.values())

def fetch_wb():
    meta = {}
    for c in paged(f"{WB_BASE}/country"):
        if (c.get("region") or {}).get("value") != "Aggregates": meta[c["id"]] = c   # drop World, regions, income groups
    out = {}
    for field, code in WB_IND.items():
        for r in wb_rows(code):
            iso3, v = r.get("countryiso3code"), r.get("value")
            if iso3 not in meta or v is None: continue
            m = meta[iso3]; iso2 = m.get("iso2Code") or iso3
            e = out.setdefault(iso2, {"iso3": iso3, "name": m["name"], "capital": m.get("capitalCity") or "",
                                      "income": (m.get("incomeLevel") or {}).get("value", "")})
            try: e[field] = [float(v), int(str(r.get("date"))[:4]), "wb"]
            except (TypeError, ValueError): pass
        time.sleep(0.3)
    return out

# ---- 2. IMF DataMapper ----
def fetch_imf(iso3_to_iso2):
    out, cap = {}, NOW.year - 1            # use the latest year up to last year (later years are forecasts)
    for field, (code, mult) in IMF_IND.items():
        try:
            series = (get(f"{IMF_BASE}/{code}").get("values") or {}).get(code)
            if not series: raise RuntimeError("no data in response")
            for iso3, yrs in series.items():
                iso2 = iso3_to_iso2.get(iso3)
                ys = sorted((int(y) for y, v in (yrs or {}).items() if v is not None and int(y) <= cap), reverse=True)
                if iso2 and ys: out.setdefault(iso2, {})[field] = [float(yrs[str(ys[0])]) * mult, ys[0], "imf"]
        except Exception as e:
            print(f"  imf {code}: {e}", file=sys.stderr)
        time.sleep(0.5)
    return out

# ---- 3. REST Countries ----
def fetch_rc():
    out = {}
    for c in get(f"{RC_BASE}/all?fields=name,cca2,cca3,capital,population,currencies,independent"):
        iso2 = c.get("cca2")
        if not iso2: continue
        cur = ", ".join(f'{v.get("name","")} ({k})' for k, v in (c.get("currencies") or {}).items())
        out[iso2] = {"iso3": c.get("cca3"), "name": (c.get("name") or {}).get("common", iso2),
                     "capital": (c.get("capital") or [""])[0], "pop": c.get("population"), "cur": cur}
    return out

def attempt(label, fn, *a):
    try:
        res = fn(*a); print(f"{label}: {len(res)} countries"); return res
    except Exception as e:
        print(f"{label}: FAILED ({e})", file=sys.stderr); return {}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/stats.json")
    ap.add_argument("--max-age-days", type=float, default=0, help="skip the fetch if the existing file is newer than this")
    ap.add_argument("--min-countries", type=int, default=150, help="refuse to write if fewer countries have a population value")
    a = ap.parse_args()
    if a.max_age_days and os.path.exists(a.out):
        try:
            gen = datetime.fromisoformat(json.load(open(a.out, encoding="utf-8"))["generated"])
            if NOW - gen < timedelta(days=a.max_age_days):
                print(f"{a.out} is fresh ({gen:%Y-%m-%d}); skipping fetch."); return
        except Exception: pass

    wb = attempt("World Bank", fetch_wb)
    rc = attempt("REST Countries", fetch_rc)
    i3 = {e["iso3"]: k for src in (rc, wb) for k, e in src.items() if e.get("iso3")}
    imf = attempt("IMF DataMapper", fetch_imf, i3)

    out, used = {}, set()
    for iso2 in set(wb) | set(rc) | set(imf):
        w, r, f = wb.get(iso2, {}), rc.get(iso2, {}), imf.get(iso2, {})
        e = {"name": w.get("name") or r.get("name") or iso2, "capital": w.get("capital") or r.get("capital") or "",
             "income": w.get("income", ""), "cur": r.get("cur", "")}
        for fld in WB_IND:
            v = w.get(fld) or f.get(fld) or ([float(r["pop"]), None, "rc"] if fld == "pop" and r.get("pop") else None)
            if v: e[fld] = v; used.add(v[2])
        out[iso2] = e

    n = sum(1 for e in out.values() if "pop" in e)
    if n < a.min_countries:
        sys.exit(f"Only {n} countries have population data (minimum {a.min_countries}); not writing {a.out}.")
    names = {"wb": "The World Bank: World Development Indicators (CC BY 4.0)", "imf": "IMF World Economic Outlook (DataMapper)",
             "rc": "REST Countries"}
    attribution = "Population and economy: " + ("; ".join(names[k] for k in ("wb", "imf", "rc") if k in used)) + \
                  (". Gaps in the first-listed source are filled from the others." if len(used) > 1 else ".")
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    tmp = a.out + ".tmp"
    json.dump({"generated": NOW.isoformat(timespec="minutes"), "attribution": attribution, "sources": sorted(used),
               "countries": out}, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, a.out)
    print(f"Wrote stats for {len(out)} countries to {a.out} (sources used: {', '.join(sorted(used))})")

if __name__ == "__main__":
    main()
