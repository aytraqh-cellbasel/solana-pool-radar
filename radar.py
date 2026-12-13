#!/usr/bin/env python3
"""
Solana New-Pool Radar
=====================

Scans the newest Solana liquidity pools and answers one question the charts
don't: can you actually trade these pools at all?

For every pool it estimates the price impact of a $1,000 buy from the pool's
onchain liquidity (constant-product approximation, impact ~ 2 * size / liquidity)
and sorts pools into Deep / Tradeable / Thin / Untradeable. It then compares
the new-pool cohort with the most liquid pools on Solana today, so the gap
between "just launched" and "actually a market" is visible.

Writes:
    out/dashboard.html   self-contained dashboard (no CDN, no JS libraries)
    out/pools.csv        one row per pool
    out/recap.md         short written recap

Data: GeckoTerminal public API (CoinGecko's onchain product, no key needed)
      + CoinGecko simple price for SOL context.

Usage:
    python3 radar.py                 # live scan: 5 pages of new pools + top pools
    python3 radar.py --pages 8       # wider scan
    python3 radar.py --offline       # rebuild from the data/ cache, no network
    python3 radar.py --open          # print the dashboard path when done

Stdlib only, Python 3.9+.
"""

import argparse
import csv
import json
import math
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
OUT_DIR = os.path.join(BASE, "out")

GT = "https://api.geckoterminal.com/api/v2"
CG = "https://api.coingecko.com/api/v3"
CG_PRO = "https://pro-api.coingecko.com/api/v3"
UA = "solana-pool-radar/1.0"

# With a CoinGecko key the onchain calls go through the CoinGecko API itself
# (api.coingecko.com/api/v3/onchain/... , or pro-api for Pro keys). Without a key
# they fall back to GeckoTerminal's public host, which serves the same onchain data.
API_KEY = os.environ.get("COINGECKO_API_KEY", "").strip()
API_TIER = os.environ.get("COINGECKO_API_TIER", "demo").strip().lower()
CG_BASE = CG_PRO if API_TIER == "pro" else CG
KEY_HEADER = "x-cg-pro-api-key" if API_TIER == "pro" else "x-cg-demo-api-key"
STABLES = {"usdt", "usdc", "usde", "usds", "dai", "fdusd", "pyusd", "busd", "tusd", "usdd", "usdp"}

TRADE_SIZE = 1000.0          # the trade we price impact for
DEEP_IMPACT = 0.01           # 1%  -> Deep
TRADEABLE_IMPACT = 0.05      # 5%  -> Tradeable
THIN_IMPACT = 0.20           # 20% -> Thin, above that Untradeable
ALIVE_LIQUIDITY = 5_000.0    # a pool that can't hold $5k is not a market
QUIET_VOLUME = 500.0         # under $500 of 24h volume is a dead pool


# --------------------------------------------------------------------------
# fetching
# --------------------------------------------------------------------------

def fetch(url, cache_name, offline=False, tries=5, headers=None):
    path = os.path.join(DATA_DIR, cache_name)
    if offline:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    all_headers = {"User-Agent": UA, "Accept": "application/json"}
    if headers:
        all_headers.update(headers)
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers=all_headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            return payload
        except urllib.error.HTTPError as exc:
            last = exc
            # Free GeckoTerminal tier throttles bursts; back off and try again.
            time.sleep(25 if exc.code == 429 else 4 + attempt * 4)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(4 + attempt * 4)
    raise SystemExit("request failed: %s (%s)" % (url, last))


def onchain(path, cache_name, offline=False):
    """One onchain endpoint, through the CoinGecko API when a key is set."""
    if API_KEY:
        return fetch(CG_BASE + "/onchain" + path, cache_name, offline,
                     headers={KEY_HEADER: API_KEY})
    return fetch(GT + path, cache_name, offline)


def solana_majors(offline):
    """Top Solana-ecosystem tokens from the classic CoinGecko API (api.coingecko.com)."""
    url = ("%s/coins/markets?vs_currency=usd&category=solana-ecosystem"
           "&order=market_cap_desc&per_page=20&page=1&price_change_percentage=24h" % CG_BASE)
    headers = {KEY_HEADER: API_KEY} if API_KEY else None
    try:
        doc = fetch(url, "cg_solana_markets.json", offline, headers=headers)
    except SystemExit:
        return []
    out = []
    for coin in doc:
        sym = (coin.get("symbol") or "")
        price = num(coin.get("current_price"))
        # Drop stablecoins and dollar-pegged treasuries: they say nothing about SOL beta.
        name = (coin.get("name") or "").lower()
        if (sym.lower() in STABLES or sym.upper().startswith("USD") or 0.80 <= price <= 1.20
                or "usd" in name or "dollar" in name or "treasury" in name or "yield" in name):
            continue
        out.append({
            "symbol": (coin.get("symbol") or "").upper(),
            "name": coin.get("name") or "",
            "price": num(coin.get("current_price")),
            "change24": num(coin.get("price_change_percentage_24h")),
            "market_cap": num(coin.get("market_cap")),
            "volume24": num(coin.get("total_volume")),
        })
        if len(out) >= 8:
            break
    return out


def load_new_pools(pages, offline):
    pools = {}
    for page in range(1, pages + 1):
        doc = onchain("/networks/solana/new_pools?page=%d" % page,
                      "new_pools_p%d.json" % page, offline)
        for row in doc.get("data", []):
            pools[row["id"]] = row
        time.sleep(3.0)
    return list(pools.values())


def load_trending(offline):
    """Pools trending on Solana today: the mature end of the market, for contrast."""
    doc = onchain("/networks/solana/trending_pools?page=1", "trending_pools_p1.json", offline)
    return doc.get("data", [])


def load_pool(address, offline):
    """One pool by address, for the 'can I trade this?' check."""
    doc = onchain("/networks/solana/pools/%s" % address, "pool_%s.json" % address, offline)
    return doc.get("data")


def log_history(rows, when):
    """Append this scan to history.jsonl so repeat runs can show how pools age."""
    path = os.path.join(DATA_DIR, "history.jsonl")
    entry = {
        "ts": when.isoformat(),
        "pools": [{"address": r["address"], "liquidity": round(r["liquidity"], 2),
                   "vol24": round(r["vol24"], 2), "trades24": r["trades24"],
                   "impact_1k": round(r["impact_1k"], 4)} for r in rows],
    }
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def load_history():
    path = os.path.join(DATA_DIR, "history.jsonl")
    if not os.path.exists(path):
        return []
    rounds = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    rounds.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rounds


def survival_table(rounds):
    """Pools from the first scan: still holding liquidity in the latest scan?"""
    if len(rounds) < 2:
        return []
    first, last = rounds[0], rounds[-1]
    latest = {p["address"]: p for p in last["pools"]}
    out = []
    for p in first["pools"]:
        now = latest.get(p["address"])
        out.append({
            "address": p["address"],
            "then": p["liquidity"],
            "now": now["liquidity"] if now else None,
            "seen": now is not None,
            "then_impact": p["impact_1k"],
            "now_impact": now["impact_1k"] if now else None,
        })
    return out


def sol_price(offline):
    try:
        doc = fetch("%s/simple/price?ids=solana&vs_currencies=usd&include_24hr_change=true" % CG,
                    "sol_price.json", offline)
        return doc.get("solana", {}).get("usd"), doc.get("solana", {}).get("usd_24h_change")
    except SystemExit:
        return None, None


# --------------------------------------------------------------------------
# analysis
# --------------------------------------------------------------------------

def num(value, default=0.0):
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def parse_time(text):
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def price_impact(liquidity, size=TRADE_SIZE):
    """Constant-product estimate: impact ~ 2 * size / liquidity, capped at 100%."""
    if liquidity <= 0:
        return 1.0
    return min(1.0, 2.0 * size / liquidity)


def impact_band(impact):
    if impact <= DEEP_IMPACT:
        return "Deep"
    if impact <= TRADEABLE_IMPACT:
        return "Tradeable"
    if impact <= THIN_IMPACT:
        return "Thin"
    return "Untradeable"


def analyse(row, now):
    a = row.get("attributes", {})
    rel = row.get("relationships", {})
    dex = ((rel.get("dex") or {}).get("data") or {}).get("id") or "unknown"
    dex = dex.replace("-solana", "").replace("solana-", "")

    created = parse_time(a.get("pool_created_at"))
    age_h = (now - created).total_seconds() / 3600 if created else None

    liquidity = num(a.get("reserve_in_usd"))
    vol = a.get("volume_usd") or {}
    v24, v1 = num(vol.get("h24")), num(vol.get("h1"))
    tx = a.get("transactions") or {}
    tx24 = tx.get("h24") or {}
    buys, sells = num(tx24.get("buys")), num(tx24.get("sells"))
    trades = buys + sells
    chg24 = num((a.get("price_change_percentage") or {}).get("h24"))

    impact = price_impact(liquidity)
    turnover = (v24 / liquidity) if liquidity > 0 else 0.0
    sell_pressure = (sells / buys) if buys > 0 else (9.9 if sells > 0 else 1.0)

    # Depth score 0-100: how much real trading this pool can absorb.
    score = (
        max(0.0, min(1.0, (0.20 - impact) / 0.20)) * 55      # depth: impact under 20%
        + max(0.0, min(1.0, math.log10(1 + trades) / math.log10(1 + 3000))) * 25
        + max(0.0, min(1.0, math.log10(1 + v24) / math.log10(1 + 300_000))) * 20
    )

    flags = []
    if liquidity < 1_000:
        flags.append("under $1k liquidity")
    elif liquidity < ALIVE_LIQUIDITY:
        flags.append("under $5k liquidity")
    if v24 < QUIET_VOLUME:
        flags.append("no 24h volume")
    if sell_pressure >= 3:
        flags.append("sell-heavy")
    if chg24 <= -70:
        flags.append("down 70%+ today")

    if liquidity < ALIVE_LIQUIDITY and v24 < QUIET_VOLUME:
        verdict = "Dead"
    elif impact > THIN_IMPACT:
        verdict = "Untradeable"
    elif flags:
        verdict = "Thin"
    elif impact <= TRADEABLE_IMPACT and trades >= 50:
        verdict = "Tradeable"
    else:
        verdict = "Thin"

    return {
        "name": a.get("name", "?"),
        "dex": dex,
        "address": a.get("address", ""),
        "created": created.isoformat() if created else "",
        "age_h": age_h,
        "liquidity": liquidity,
        "vol24": v24,
        "vol1": v1,
        "turnover": turnover,
        "trades24": trades,
        "buys": buys,
        "sells": sells,
        "chg24": chg24,
        "impact_1k": impact,
        "band": impact_band(impact),
        "score": round(score, 1),
        "verdict": verdict,
        "flags": flags,
    }


def median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return 0.0
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def age_funnel(rows):
    bands = [("under 1h", 0, 1), ("1-6h", 1, 6), ("6-24h", 6, 24), ("1-7d", 24, 168), ("over 7d", 168, 10**6)]
    out = []
    for label, lo, hi in bands:
        band = [r for r in rows if r["age_h"] is not None and lo <= r["age_h"] < hi]
        if not band:
            continue
        deep = [r for r in band if r["impact_1k"] <= TRADEABLE_IMPACT]
        alive = [r for r in band if r["liquidity"] >= ALIVE_LIQUIDITY and r["vol24"] >= QUIET_VOLUME]
        out.append({
            "band": label,
            "n": len(band),
            "deep": len(deep),
            "alive": len(alive),
            "median_liq": median([r["liquidity"] for r in band]),
            "median_impact": median([r["impact_1k"] for r in band]),
        })
    return out


def dex_table(rows):
    by_dex = {}
    for r in rows:
        by_dex.setdefault(r["dex"], []).append(r)
    table = []
    for dex, group in by_dex.items():
        if len(group) < 2:
            continue
        table.append({
            "dex": dex,
            "n": len(group),
            "median_liq": median([g["liquidity"] for g in group]),
            "median_impact": median([g["impact_1k"] for g in group]),
            "share_deep": sum(1 for g in group if g["impact_1k"] <= TRADEABLE_IMPACT) / len(group),
        })
    return sorted(table, key=lambda d: -d["median_liq"])


def band_counts(rows):
    counts = {}
    for r in rows:
        counts[r["band"]] = counts.get(r["band"], 0) + 1
    return counts


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------

def money(value):
    if value >= 1_000_000_000:
        return "$%.2fB" % (value / 1_000_000_000)
    if value >= 1_000_000:
        return "$%.1fM" % (value / 1_000_000)
    if value >= 1_000:
        return "$%.0fk" % (value / 1_000)
    return "$%.0f" % value


def pct(value):
    if value <= 0:
        return "0%"
    if value >= 0.999:
        return "100%"
    if value < 0.001:
        return "<0.1%"
    return "%.1f%%" % (value * 100)


def age_label(hours):
    if hours is None:
        return "?"
    if hours < 1:
        return "%dm" % max(1, int(hours * 60))
    if hours < 48:
        return "%dh" % int(hours)
    return "%dd" % int(hours / 24)


CSS = """
:root{--bg:#0a0e13;--panel:#111823;--panel2:#0e141d;--line:#1d2836;--ink:#e7eef7;--dim:#8ba0b8;
--deep:#3ddc97;--trade:#7cc4ff;--thin:#ffc857;--dead:#ff6b6b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:34px 20px 70px}
h1{font-size:27px;margin:0 0 6px;letter-spacing:-.01em}
h2{font-size:13px;margin:38px 0 12px;color:var(--dim);font-weight:700;
letter-spacing:.08em;text-transform:uppercase}
.sub{color:var(--dim);margin:0 0 26px;max-width:70ch}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:15px 16px}
.card .k{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:600}
.card .v{font-size:25px;font-weight:650;margin-top:7px;font-variant-numeric:tabular-nums}
.card .s{color:var(--dim);font-size:12px;margin-top:2px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:1px solid var(--line);
border-radius:12px;overflow:hidden}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid var(--line);
font-variant-numeric:tabular-nums;font-size:14px}
th{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.06em;font-weight:700;
background:var(--panel2)}
tr:last-child td{border-bottom:0}
.pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;font-weight:650}
.Deep{background:rgba(61,220,151,.15);color:var(--deep)}
.Tradeable{background:rgba(124,196,255,.15);color:var(--trade)}
.Thin{background:rgba(255,200,87,.15);color:var(--thin)}
.Untradeable,.Dead{background:rgba(255,107,107,.15);color:var(--dead)}
.bar{height:6px;border-radius:3px;background:linear-gradient(90deg,#3ddc97,#7cc4ff);
display:inline-block;vertical-align:middle;margin-right:7px}
.note{color:var(--dim);font-size:13px;margin:10px 0 0;max-width:80ch}
.flag{color:var(--thin);font-size:12px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;color:var(--dim)}
.split{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:760px){.split{grid-template-columns:1fr}}
"""


def bar(score, width=80):
    return '<span class="bar" style="width:%dpx"></span>' % max(2, int(score / 100 * width))


def liquidity_buckets(rows):
    edges = [(0, 1_000, "under $1k"), (1_000, 5_000, "$1k-5k"), (5_000, 20_000, "$5k-20k"),
             (20_000, 100_000, "$20k-100k"), (100_000, 1_000_000, "$100k-1M"), (1_000_000, 10**12, "over $1M")]
    out = []
    for lo, hi, label in edges:
        out.append((label, sum(1 for r in rows if lo <= r["liquidity"] < hi)))
    return out


def majors_table(majors):
    if not majors:
        return ""
    body = "".join(
        "<tr><td>%s<div class=\"mono\">%s</div></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
        % (m["symbol"], m["name"][:22], ("$%.4f" % m["price"]) if m["price"] < 1 else money(m["price"]),
           ("%+.1f%%" % m["change24"]), money(m["market_cap"]), money(m["volume24"]))
        for m in majors
    )
    return ("<h2>Solana majors, from the CoinGecko API</h2>"
            "<table><thead><tr><th>Token</th><th>Price</th><th>24h</th><th>Market cap</th>"
            "<th>24h volume</th></tr></thead><tbody>%s</tbody></table>"
            "<p class=\"note\">Top Solana-ecosystem tokens by market cap, excluding stablecoins, "
            "from api.coingecko.com /coins/markets. The pool tables above come from the onchain "
            "endpoints, so the dashboard runs on CoinGecko data end to end.</p>" % body)


def render_dashboard(rows, established, dexes, meta):
    counts = band_counts(rows)
    untradeable = sum(1 for r in rows if r["impact_1k"] > TRADEABLE_IMPACT)
    tradable = len(rows) - untradeable
    top = sorted([r for r in rows if r["liquidity"] > 0],
                 key=lambda r: (r["impact_1k"], -r["trades24"]))[:12]

    cards = [
        ("Pools scanned", "%d" % len(rows), "launched in the last few hours"),
        ("$1k buy under 5%", "%d" % tradable, pct(tradable / len(rows)) + " of the sample"),
        ("Median liquidity", money(median([r["liquidity"] for r in rows])),
         "trending today: " + money(median([r["liquidity"] for r in established]))),
        ("$1k costs 5%+", "%d" % untradeable, pct(untradeable / len(rows)) + " of the sample"),
    ]
    if meta.get("sol_price"):
        cards.append(("SOL", "$%.0f" % meta["sol_price"], "%+.1f%% 24h" % (meta.get("sol_change") or 0)))

    card_html = "".join(
        '<div class="card"><div class="k">%s</div><div class="v">%s</div><div class="s">%s</div></div>'
        % (k, v, s) for k, v, s in cards
    )

    def cohort(name, group):
        if not group:
            return ""
        share = sum(1 for r in group if r["impact_1k"] <= TRADEABLE_IMPACT) / len(group)
        funded = [r["impact_1k"] for r in group if r["liquidity"] > 0]
        return ("<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                % (name, len(group), money(median([r["liquidity"] for r in group])),
                   pct(median(funded)) if funded else "n/a", pct(share),
                   age_label(median([r["age_h"] for r in group if r["age_h"]]))))

    cohort_rows = (cohort("Launched in the last few hours", rows)
                   + cohort("Trending on Solana today", established))

    band_rows = ""
    for label, key in (("Deep (1% impact or less)", "Deep"),
                       ("Tradeable (up to 5%)", "Tradeable"),
                       ("Thin (5-20%)", "Thin"),
                       ("Untradeable (over 20%)", "Untradeable")):
        n = counts.get(key, 0)
        share = n / len(rows) if rows else 0
        band_rows += ('<tr><td><span class="pill %s">%s</span></td><td>%d</td><td>%s</td>'
                      '<td><span class="bar" style="width:%dpx"></span></td></tr>'
                      % (key, label, n, pct(share), max(1, int(share * 220))))

    new_buckets = liquidity_buckets(rows)
    est_buckets = dict(liquidity_buckets(established))
    dist_rows = "".join(
        '<tr><td>%s</td><td>%d</td><td>%s</td><td><span class="bar" style="width:%dpx"></span></td></tr>'
        % (label, n, pct(n / len(rows) if rows else 0),
           max(1, int((n / len(rows) if rows else 0) * 200)))
        for label, n in new_buckets
    )
    est_line = ", ".join("%s: %d" % (label, est_buckets.get(label, 0)) for label, _ in new_buckets)

    dex_rows = "".join(
        "<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td></tr>"
        % (d["dex"], d["n"], money(d["median_liq"]), pct(d["median_impact"]), pct(d["share_deep"]))
        for d in dexes
    )

    surv = survival_table(load_history())
    surv_html = ""
    if surv:
        still = sum(1 for x in surv if x["seen"] and x["now"] >= ALIVE_LIQUIDITY)
        rows_html = ""
        for x in sorted(surv, key=lambda y: -(y["now"] or 0))[:10]:
            rows_html += ("<tr><td class=\"mono\">%s...</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                          % (x["address"][:8], money(x["then"]),
                             money(x["now"]) if x["seen"] else "dropped out of the new list",
                             ("gone" if not x["seen"] else
                              ("above $5k" if x["now"] >= ALIVE_LIQUIDITY else "below $5k"))))
        surv_html = ("""<h2>Repeat scans: what happened to the first batch</h2>
<table><thead><tr><th>Pool</th><th>Liquidity at first scan</th><th>Latest scan</th><th>Status</th></tr></thead>
<tbody>%s</tbody></table>
<p class="note">The newest-pools list turns over in minutes, so pools drop out of it quickly; that is
why this table mostly reads "dropped out". %d of the %d pools from the first scan still held at least
$5,000 of liquidity in the latest scan. Run --watch over hours to watch the cohort fade.</p>""" % (rows_html, still, len(surv)))

    pool_rows = ""
    for r in top:
        flags = ", ".join(r["flags"]) if r["flags"] else "&mdash;"
        pool_rows += (
            '<tr><td>%s<div class="mono">%s</div></td><td>%s</td><td>%s</td><td>%s</td>'
            "<td>%s</td><td>%s</td><td>%s</td><td><span class=\"pill %s\">%s</span></td>"
            '<td class="flag">%s</td></tr>'
            % (r["name"].replace("<", "&lt;"), r["address"][:8] + "...", r["dex"], age_label(r["age_h"]),
               money(r["liquidity"]), money(r["vol24"]), "%d" % r["trades24"], pct(r["impact_1k"]),
               r["band"], r["verdict"], flags)
        )

    html = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Solana New-Pool Radar</title><style>__CSS__</style></head>
<body><div class="wrap">
<h1>Solana new-pool radar</h1>
<p class="sub">Every pool on this page launched within hours. The question is not whether the chart is
green, it is whether the pool can absorb a normal trade. Price impact below is the estimated cost of a
$1,000 buy, from each pool's live onchain liquidity. Data: CoinGecko onchain endpoints and
/coins/markets, generated __GEN__.</p>
<div class="cards">__CARDS__</div>

__MAJORS__

<h2>New pools vs pools trending today</h2>
<table><thead><tr><th>Cohort</th><th>Pools</th><th>Median liquidity</th><th>Median $1k impact</th><th>$1k under 5%</th><th>Median age</th></tr></thead>
<tbody>__COHORT__</tbody></table>
<p class="note">The gap is the story: a pool needs liquidity before anyone can trade it, and almost
none of it exists in the first hours after launch.</p>

<h2>How much of a market is there</h2>
<table><thead><tr><th>Band</th><th>Pools</th><th>Share</th><th></th></tr></thead>
<tbody>__BANDS__</tbody></table>
<p class="note">Impact is estimated with the constant-product rule, impact = 2 x trade / liquidity.
A pool in the Thin band costs 5-20% to enter with $1,000, more than most trades can earn back.</p>

<h2>Liquidity distribution, new pools</h2>
<table><thead><tr><th>Liquidity</th><th>Pools</th><th>Share</th><th></th></tr></thead>
<tbody>__DIST__</tbody></table>
<p class="note">For contrast, the 20 pools trending on Solana today sit at __EST__.</p>

__SURV__

<h2>By DEX</h2>
<table><thead><tr><th>DEX</th><th>New pools</th><th>Median liquidity</th><th>Median impact</th><th>$1k under 5%</th></tr></thead>
<tbody>__DEX__</tbody></table>

<h2>Deepest of the new pools</h2>
<table><thead><tr><th>Pool</th><th>DEX</th><th>Age</th><th>Liquidity</th><th>24h volume</th><th>Trades</th><th>$1k impact</th><th>Band</th><th>Flags</th></tr></thead>
<tbody>__POOLS__</tbody></table>
<p class="note">Sorted by price impact, so the top of this table is the least bad of a bad cohort.
A screen for where liquidity actually is, not investment advice.</p>
</div></body></html>
"""
    for token, value in (("__CSS__", CSS), ("__GEN__", meta["generated"]), ("__CARDS__", card_html),
                         ("__COHORT__", cohort_rows), ("__BANDS__", band_rows), ("__DIST__", dist_rows),
                         ("__EST__", est_line), ("__SURV__", surv_html), ("__MAJORS__", majors_table(meta.get("majors") or [])), ("__DEX__", dex_rows), ("__POOLS__", pool_rows)):
        html = html.replace(token, value)
    return html


def render_recap(rows, established, dexes, meta):
    tradable = sum(1 for r in rows if r["impact_1k"] <= TRADEABLE_IMPACT)
    thin_or_worse = sum(1 for r in rows if r["impact_1k"] > THIN_IMPACT)
    top = sorted([r for r in rows if r["liquidity"] > 0],
                 key=lambda r: (r["impact_1k"], -r["trades24"]))[:5]
    ages = [r["age_h"] for r in rows if r["age_h"] is not None]

    lines = ["# Solana new-pool radar, %s" % meta["generated"], ""]
    lines.append("Scanned the %d newest pools on Solana (median age %s, oldest %s at scan time)."
                 % (len(rows), age_label(median(ages)), age_label(max(ages) if ages else None)))
    lines.append("")
    lines.append("- %d of %d new pools (%s) can absorb a $1,000 buy at under 5%% price impact."
                 % (tradable, len(rows), pct(tradable / len(rows))))
    lines.append("- %d of them (%s) move more than 20%% on a $1,000 buy."
                 % (thin_or_worse, pct(thin_or_worse / len(rows))))
    lines.append("- Median liquidity of the new pools is %s, against %s for the pools trending on "
                 "Solana today (median age %s)."
                 % (money(median([r["liquidity"] for r in rows])),
                    money(median([r["liquidity"] for r in established])),
                    age_label(median([r["age_h"] for r in established if r["age_h"]]))))
    if dexes:
        lines.append("- Busiest launcher in the sample: %s, %d new pools, median liquidity %s, "
                     "median $1k impact %s." % (dexes[0]["dex"], dexes[0]["n"],
                                                 money(dexes[0]["median_liq"]),
                                                 pct(dexes[0]["median_impact"])))
    majors = meta.get("majors") or []
    if majors:
        top_vol = sum(m["volume24"] for m in majors)
        lines.append("- The top %d Solana-ecosystem tokens (CoinGecko /coins/markets) turned over %s "
                     "in 24h between them; SOL itself is $%.2f, %+.1f%% on the day."
                     % (len(majors), money(top_vol), majors[0]["price"] if majors[0]["symbol"] == "SOL" else
                        next((m["price"] for m in majors if m["symbol"] == "SOL"), 0.0),
                        next((m["change24"] for m in majors if m["symbol"] == "SOL"), 0.0)))
    lines.append("")
    lines.append("## Deepest of the new pools")
    lines.append("")
    for r in top:
        lines.append("- **%s** (%s, %s old): %s liquidity, %s 24h volume, %d trades, $1k impact %s%s"
                     % (r["name"], r["dex"], age_label(r["age_h"]), money(r["liquidity"]),
                        money(r["vol24"]), r["trades24"], pct(r["impact_1k"]),
                        (" - " + ", ".join(r["flags"])) if r["flags"] else ""))
    lines.append("")
    lines.append("Data: %s and CoinGecko /coins/markets. Generated by radar.py." % meta.get("source"))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Score how tradable the newest Solana pools are.")
    ap.add_argument("--pages", type=int, default=5, help="pages of new pools to scan (20 per page)")
    ap.add_argument("--offline", action="store_true", help="use the data/ cache, no network")
    ap.add_argument("--open", action="store_true", help="print the dashboard path when done")
    ap.add_argument("--pool", help="check one pool address: price impact at $100, $1,000 and $10,000")
    ap.add_argument("--watch", type=int, metavar="SECONDS",
                    help="keep scanning every N seconds (min 60), appending to the history log")
    ap.add_argument("--rounds", type=int, default=1, help="with --watch, how many scans to run")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    os.makedirs(DATA_DIR, exist_ok=True)

    if args.pool:
        row = load_pool(args.pool, args.offline)
        if not row:
            raise SystemExit("pool not found: %s" % args.pool)
        r = analyse(row, datetime.now(timezone.utc))
        print("%s on %s" % (r["name"], r["dex"]))
        print("liquidity %s | 24h volume %s | %d trades | age %s"
              % (money(r["liquidity"]), money(r["vol24"]), r["trades24"], age_label(r["age_h"])))
        for size in (100, 1_000, 10_000, 100_000):
            print("  $%-7s buy -> %.1f%% price impact" % (format(size, ","), price_impact(r["liquidity"], size) * 100))
        print("verdict: %s (%s)" % (r["verdict"], r["band"]))
        return

    if args.offline:
        stamp = os.path.getmtime(os.path.join(DATA_DIR, "new_pools_p1.json"))
        now = datetime.fromtimestamp(stamp, timezone.utc)
    else:
        now = datetime.now(timezone.utc)
    rounds = max(1, args.rounds)
    for round_index in range(rounds):
        if round_index:
            time.sleep(max(60, args.watch or 60))
            now = datetime.now(timezone.utc)
        scan(now, args)

    if args.watch:
        print("history: %d scans logged in data/history.jsonl" % len(load_history()))


def scan(now, args):
    raw = load_new_pools(args.pages, args.offline)
    est_raw = load_trending(args.offline)

    rows = [analyse(r, now) for r in raw]
    rows = [r for r in rows if r["name"] != "?"]
    established = [analyse(r, now) for r in est_raw]
    established = [r for r in established if r["name"] != "?"]
    if not rows:
        raise SystemExit("no pools returned; check the network or run --offline")

    price, change = sol_price(args.offline)
    majors = solana_majors(args.offline)
    meta = {"generated": now.strftime("%Y-%m-%d %H:%M UTC"), "sol_price": price,
            "sol_change": change, "majors": majors,
            "source": ("CoinGecko API /onchain (key)" if API_KEY else "GeckoTerminal public API")}

    dexes = dex_table(rows)

    if not args.offline:
        log_history(rows, now)

    with open(os.path.join(OUT_DIR, "dashboard.html"), "w", encoding="utf-8") as fh:
        fh.write(render_dashboard(rows, established, dexes, meta))
    with open(os.path.join(OUT_DIR, "recap.md"), "w", encoding="utf-8") as fh:
        fh.write(render_recap(rows, established, dexes, meta))

    fields = ["name", "dex", "address", "created", "age_h", "liquidity", "vol24", "vol1", "turnover",
              "trades24", "buys", "sells", "chg24", "impact_1k", "band", "score", "verdict", "flags"]
    with open(os.path.join(OUT_DIR, "pools.csv"), "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in sorted(rows, key=lambda x: (-x["score"], x["impact_1k"])):
            row = dict(r)
            row["flags"] = "; ".join(r["flags"])
            row["age_h"] = "" if r["age_h"] is None else round(r["age_h"], 2)
            row["impact_1k"] = round(r["impact_1k"], 4)
            writer.writerow(row)

    tradable = sum(1 for r in rows if r["impact_1k"] <= TRADEABLE_IMPACT)
    print("scanned %d new pools | $1k under 5%% impact: %d (%.0f%%)"
          % (len(rows), tradable, 100.0 * tradable / len(rows)))
    print("trending comparison: %d pools, median liquidity %s"
          % (len(established), money(median([r["liquidity"] for r in established]))))
    if args.open:
        print(os.path.join(OUT_DIR, "dashboard.html"))


if __name__ == "__main__":
    main()
