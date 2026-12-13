# Submission pack: Long Tail hackathon, Analytics, Data & Media track

Listing: https://superteam.fun/earn/listing/long-tail-analytics-data-and-media-with-coingecko-data
Deadline: 15 Dec 2026, 23:59 UTC (16 Dec, 01:59 Cairo time)
Prizes: 1st $3,000 USDC + 1 year Lite plan, 2nd $2,000 + plan, 3rd $1,250 + plan, 4th and 5th a
1-year Analyst plan. 5 winners in this track, 201 submissions when checked on 13 Dec.

## What is already built

- `radar.py` — the whole tool, Python standard library only, no API key needed.
- `README.md` — setup, how CoinGecko data is used, how Solana is used, limits.
- `out/dashboard.html` + `out/dashboard.png` — the dashboard.
- `out/pools.csv`, `out/recap.md` — the data and the written recap.
- `DEMO_SCRIPT.md` — the 3-minute video script.
- `.env.example`, `LICENSE` (MIT).

## What only Basel can do (in this order)

1. **Create a Superteam Earn account** at https://earn.superteam.fun with an email address and a
   talent profile. No ID needed for this step.
2. **Add a Solana wallet address** to the Earn profile. This is where a prize would be paid. Any
   wallet he already has is fine; the address is a public string, never a seed phrase.
3. **Push the project to a public GitHub repo.** Create the repo, upload the folder, confirm the
   repo is public and the README renders with the screenshot.
4. **Record the demo video** using `DEMO_SCRIPT.md`. Upload to YouTube (unlisted is fine) or Loom,
   then open the link in a private window to check it works for anyone.
5. **Post a build update on X** tagging @coingecko_api and @superteam. The listing asks for it
   ("build in public"), and it costs one post.
6. **Submit on Earn** before 16 Dec 01:59 Cairo time with: live app/demo link (the repo, since there
   is no hosted UI), public GitHub repo link, demo video link, and a short description.

## Submission description (edit the numbers if he re-runs it)

> Solana new-pool radar answers one question the launch charts don't: how much of a market is
> actually there? It scans the newest Solana pools through GeckoTerminal (CoinGecko's onchain API),
> estimates the price impact of a $1,000 buy on each pool from its live onchain liquidity, and puts
> the newest cohort next to the pools trending on Solana today.
>
> In the run on 13 Dec: of the 87 newest Solana pools (median age 2 minutes), none could absorb a
> $1,000 buy at under 5% price impact, and 81 of them moved more than 20%. Median liquidity of that
> cohort was $1k, against $134k for the 20 pools trending on Solana today (median age 31 days).
>
> It also works on a single pool: `python3 radar.py --pool <address>` gives the impact for a $100,
> $1,000, $10,000 and $100,000 buy and a verdict. Run with `--watch`, every scan is logged, so the
> dashboard starts showing which pools from the first scan kept their liquidity and which faded.
>
> Python standard library only, no API key, runs offline from its cache. README documents setup, the
> CoinGecko endpoints used and the Solana onchain data behind every number.

## Before submitting, check

- [ ] Repo is public and the README screenshot loads.
- [ ] Video link opens in a private window and is under 3 minutes.
- [ ] README has "How CoinGecko API is used" and "How Solana is used" sections (it does).
- [ ] No API key or wallet seed phrase anywhere in the repo.
- [ ] Coingecko attribution is visible in the dashboard footer line (it is).
- [ ] Submission sent before the deadline; screenshot the confirmation page.

## Note on payout

Superteam's own FAQ says rewards for listings sponsored by external companies are paid to the wallet
on the Earn profile, and that sponsors "occasionally" ask for invoices or KYC. This hackathon is
sponsored by Coingecko, so a wallet payout is the expected route, but that is not confirmed in
writing. Worth asking in the hackathon Telegram/Discord before investing the two days: "Is KYC
required to receive a USDC prize in the Long Tail hackathon?" If the answer is yes, this track is
not usable without a national ID.
