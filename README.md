# Solana new-pool radar

Most new-token dashboards show you a price chart. This one answers the question that decides
whether you can act at all: **how much of a market is actually there?**

For every pool it estimates the price impact of a $1,000 buy from the pool's live onchain
liquidity, sorts pools into Deep / Tradeable / Thin / Untradeable, and puts the newest cohort
next to the pools trending on Solana today. The gap between those two cohorts is the point.

![Dashboard](dashboard.png)

## What it found in one run

- The 87 newest Solana pools (median age 2 minutes): **none could absorb a $1,000 buy at under 5%
  price impact**. 81 of them moved more than 20%.
- Median liquidity of that cohort: **$1k**. The 20 pools trending on Solana today: **$134k**,
  median age 31 days.
- For scale, the top eight Solana-ecosystem tokens turned over **$2.26B** in 24 hours between them
  (CoinGecko `/coins/markets`). The whole new-pool cohort is a rounding error next to that.
- 32 of the 87 pools (37%) held under $1,000 of liquidity in total.

A new pool is not a market yet. Treating a launch chart as tradable is how people pay 20% to
enter and another 20% to leave.

## Run it

```bash
python3 radar.py                 # scan the newest pools, write out/
python3 radar.py --pages 8       # wider scan (20 pools per page)
python3 radar.py --offline       # rebuild the dashboard from data/ with no network
python3 radar.py --watch 300 --rounds 12   # rescan every 5 minutes, log the cohort over time
python3 radar.py --pool <pool_address>     # can I trade this one pool?
```

No dependencies beyond the Python 3.9+ standard library. No API key required.

Outputs land in `out/`:

| File | What it is |
| --- | --- |
| `dashboard.html` | Self-contained dashboard. Open it in a browser, no server, no CDN. |
| `pools.csv` | One row per pool with every metric, for a spreadsheet. |
| `recap.md` | A short written recap of the scan. |

`--pool` is the everyday use: paste a pool address from any Solana DEX and get the price impact
for a $100, $1,000, $10,000 and $100,000 buy, plus a verdict.

```
$ python3 radar.py --pool 12y22NrWKkEM7evms59xr8VFcBoLu1aqspmtv77DQXv2
BEAT / SOL on pumpswap
liquidity $105k | 24h volume $11.0M | 247542 trades | age 21h
  $100     buy -> 0.2% price impact
  $1,000   buy -> 1.9% price impact
  $10,000  buy -> 19.0% price impact
  $100,000 buy -> 100.0% price impact
verdict: Tradeable (Tradeable)
```

![CLI](cli.png)

## How CoinGecko API is used

CoinGecko is the data source for everything on the page, on two paths:

- **CoinGecko onchain endpoints** (`api.coingecko.com/api/v3/onchain/...`, or `pro-api.coingecko.com`
  for a Pro key): `onchain/networks/solana/new_pools` for the newest Solana pools,
  `onchain/networks/solana/trending_pools` for the mature comparison cohort, and
  `onchain/networks/solana/pools/{address}` for the single-pool check. Pool liquidity
  (`reserve_in_usd`), 24h volume, trade counts and pool creation time all come from these responses.
  Set `COINGECKO_API_KEY` and the tool calls them with the `x-cg-demo-api-key` (or
  `x-cg-pro-api-key`) header. With no key it calls the same three endpoints on GeckoTerminal's public
  host, `api.geckoterminal.com/api/v2`, which serves the same onchain data keylessly, so a judge can
  run the project with nothing configured.
- **Classic CoinGecko API**: `api.coingecko.com/api/v3/coins/markets` with
  `category=solana-ecosystem` for the "Solana majors" table (price, 24h change, market cap, 24h
  volume for the top Solana-ecosystem tokens, stablecoins filtered out). This call is in the core
  loop of every run, keyed or not.
- **CoinGecko simple price**: `api.coingecko.com/api/v3/simple/price` for the SOL price and 24h
  change in the header.

Responses are cached in `data/`, so `--offline` rebuilds the dashboard with no network call. Data is
attributed in the dashboard copy and in the recap line.

## How Solana is used

The product is built entirely on Solana onchain data: Solana DEX pools (pump.fun, pumpswap,
Raydium LaunchLab, Meteora DAMM and DBC) and their live reserves, volume and trade counts, read
through GeckoTerminal's `solana` network endpoints. Liquidity, not price, is the thing being
measured, because on Solana the pool reserves are what decide whether a trade can execute.

## How the numbers are made

- **Price impact**: constant-product approximation, `impact ≈ 2 × trade size / pool liquidity`,
  capped at 100%. This is the standard estimate for an AMM pool and sorts pools into orders of
  magnitude correctly. It is an estimate, not a quote: fees, concentrated liquidity and routing all
  move the real number.
- **Cohorts**: "new" is the newest pools on Solana right now; "trending" is GeckoTerminal's
  trending list, the mature end of the same market.
- **History**: every live scan appends to `data/history.jsonl`, so `--watch` runs let the dashboard
  show what happened to the pools from the first scan.

## Limits, stated plainly

- Liquidity is measured at one instant. A pool can be drained a minute later.
- The impact model ignores fees, MEV and concentrated-liquidity ranges.
- GeckoTerminal's free tier rate-limits bursts; the script backs off and retries on HTTP 429.
- Nothing here is investment advice. It is a screen for where liquidity is, before you trade.

## Files

```
radar.py              the whole tool, stdlib only
dashboard.html        a real generated run, committed as a sample
dashboard.png         screenshot of that run
cli.png               the --pool output
pools.csv             the table from that run
recap.md              the written recap from that run
env.example.txt       copy to .env to add a CoinGecko key (optional)
```

`python3 radar.py` writes fresh copies into `out/`.

## License

MIT.
