# Demo video script (3 minutes max)

Record the screen, not your face. Keep the mouse moving slowly and narrate over it. The judges
watch this to see whether the thing runs, so show real output, not slides.

## 0:00-0:20 — the problem

"This is a Solana token that launched four minutes ago. The chart says the price went up 40%. What
the chart doesn't say is that the pool holds 700 dollars of liquidity, so a 1,000 dollar buy moves
the price 100%. The new-pool chart is not a market. I wanted a tool that tells me how much of a
market is actually there before I touch anything."

## 0:20-0:45 — what it is

"Solana new-pool radar. It scans the newest pools on Solana, estimates the price impact of a 1,000
dollar buy on each one from the pool's live onchain liquidity, and puts that next to the pools
trending on Solana today. Data comes from GeckoTerminal, CoinGecko's onchain API."

## 0:45-1:30 — the dashboard

Run `python3 radar.py`, then open `out/dashboard.html`.

Point at, in this order:
1. the four cards: pools scanned, how many can absorb $1k, median liquidity, how many cost 5%+;
2. the cohort table: new pools vs trending pools, median liquidity and median impact;
3. the liquidity distribution: most new pools sit under $1k;
4. the deepest-pools table: even the best of the cohort is in the Thin band.

Say the number out loud once: "of the 87 newest pools, none could take a 1,000 dollar buy at under
5% impact, and 81 moved more than 20%."

## 1:30-2:00 — the everyday use

```
python3 radar.py --pool 12y22NrWKkEM7evms59xr8VFcBoLu1aqspmtv77DQXv2
```

"This is the part I actually use. Paste any pool address, get the impact for a 100, 1,000, 10,000
and 100,000 dollar buy, and a verdict. This pool holds 105k, so a 1,000 dollar buy costs 1.9%, and
10,000 costs 19%. Now I know my size before I trade."

## 2:00-2:30 — it accumulates

`python3 radar.py --watch 300 --rounds 12`

"Run it on a schedule and every scan appends to a history log, so the dashboard starts showing what
happened to the cohort from the first scan: which pools kept their liquidity, which faded. The
interesting question for this track isn't a snapshot, it's the survival curve."

## 2:30-2:55 — how it's built and what's honest about it

"Plain Python, standard library only, no key needed. GeckoTerminal for the pools, CoinGecko for SOL
price. Impact is the constant-product estimate, two times trade size over liquidity, which is an
estimate and not a quote, and the README says so. Liquidity is a snapshot; a pool can be drained a
minute later."

## 2:55-3:00 — close

"Repo, README and the CSV are linked below. It runs offline from the cache too, so you can try it
without a key."

## Recording notes

- 1080p, no notifications, no wallet windows, no personal tabs.
- Upload to YouTube (unlisted is fine) or Loom and check the link opens in a private window.
- Put the video link in the submission form, not only in the README.
