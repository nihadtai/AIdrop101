# Apify marketplace and supplier Actors for a dropshipping product-research agent (checked 2026-12-03)

## Per marketplace: which Actors, at what price, with what fields and limits?

### Takeaway
Every requested marketplace has at least one actively run Actor. The core ones (Amazon bestsellers, Amazon search with "bought in past month", AliExpress search, 1688/CJ supply) cost about $0.0014-0.005 per row on the Starter plan. Only the Amazon, general e-commerce and a few lines of Actors from `junglee`/`apify` are vendor-backed; the rest are community Actors that can change price or break at short notice.

### Cited Findings

**How to read the table.** Prices are USD per 1,000 results as "Free-plan tier / Starter (Bronze) tier". SR = SUCCEEDED / all public runs in last 30 days; u30 = users in last 30 days; rating is out of 5 (number of reviews). Stats and tier prices come from Apify's public no-auth API, `https://api.apify.com/v2/acts/{user}~{name}` and `https://api.apify.com/v2/store?search=...`, fetched 2026-12-03. All Actors listed were last run 2026-12-03 and not flagged deprecated; "mod" is the last-modified date. SR measures run completion, not data accuracy or completeness. Store pages often headline "from $X", which is usually the higher-tier discounted price, not the Free/Starter price. Each Actor URL is `https://apify.com/<id>`.

| Marketplace / job | Actor ID (link) | Maintainer | $/1k Free / Starter | u30 | SR | Rating (n) | mod |
|---|---|---|---|---|---|---|---|
| Generic multi-store | [apify/e-commerce-scraping-tool](https://apify.com/apify/e-commerce-scraping-tool) | Apify official | product $6.00 / $1.50; listing $0.50 / $0.42; + proxy/browser surcharges | 743 | 96.8% | 4.31 (53) | 12-02 |
| Amazon bestsellers / movers / new | [junglee/amazon-bestsellers](https://apify.com/junglee/amazon-bestsellers) | Junglee (Apify) | $5.90 / $5.00 | 573 | 99.2% | 4.25 (12) | 12-02 |
| Amazon bestsellers, cheap | [santamaria-automations/amazon-bestsellers-scraper](https://apify.com/santamaria-automations/amazon-bestsellers-scraper) | community | $1.00 / $0.90 + $0.001 start | 334 | 99.9% | none | 12-01 |
| Amazon product details | [junglee/Amazon-crawler](https://apify.com/junglee/amazon-crawler) | Junglee (Apify) | $5.00 / $4.00 (offer, seller $2.50 / $2.00 extra) | 3,355 | 99.5% | 4.16 (58) | 12-02 |
| Amazon details incl. "bought" label | [delicious_zebu/amazon-product-details-scraper](https://apify.com/delicious_zebu/amazon-product-details-scraper) | community | $2.50 / $2.50 | 362 | 100% | 5.0 (23) | 12-02 |
| Amazon search + "bought in past month" | [automation-lab/amazon-scraper](https://apify.com/automation-lab/amazon-scraper) | community | $1.40 / $1.40 + $0.001 start | 231 | 99.3% | 5.0 (1) | 11-26 |
| Amazon search/lists, newest and cheapest | [arcadium/amazon-products](https://apify.com/arcadium/amazon-products) | community | search $0.54; bestseller $5.31 / $4.50; product $2.25 / $1.80 | 11 | 98.8% | none | 11-25 |
| Amazon cheap all-purpose | [alfalfa/amazon-product-scraper](https://apify.com/alfalfa/amazon-product-scraper) | community | $0.28 / $0.27; full details +$1.00 / $0.95 | 288 | 99.6% | 5 (1) | 12-02 |
| Amazon reviews | [axesso_data/amazon-reviews-scraper](https://apify.com/axesso_data/amazon-reviews-scraper) | community (vendor Axesso) | $1.50 flat (price changed 2026-12-03) | 1,620 | 100% | 4.04 (42) | 11-19 |
| Amazon reviews | [junglee/amazon-reviews-scraper](https://apify.com/junglee/amazon-reviews-scraper) | Junglee (Apify) | $6.00 / $5.00 | 2,547 | 98.2% | 2.70 (46) | 12-02 |
| AliExpress search | [piotrv1001/aliexpress-listings-scraper](https://apify.com/piotrv1001/aliexpress-listings-scraper) | community | $2.50 / $2.50 | 259 | 98.7% | 4.95 (4) | 11-13 |
| AliExpress details | [piotrv1001/aliexpress-product-details-scraper](https://apify.com/piotrv1001/aliexpress-product-details-scraper) | community | $8.00 / $8.00 | 563 | 91.8% | none | 11-12 |
| AliExpress all-in-one | [zen-studio/aliexpress-scraper](https://apify.com/zen-studio/aliexpress-scraper) | community | search $2.49; detail $3.99; review $1.49 | 595 | 98.9% | none | 12-03 |
| AliExpress | [devcake/aliexpress-products-scraper](https://apify.com/devcake/aliexpress-products-scraper) | community | $2.00 / $1.83 | 182 | 99.8% | 5.0 (2) | 11-09 |
| 1688 wholesale | [zen-studio/1688-wholesale-scraper](https://apify.com/zen-studio/1688-wholesale-scraper) | community | $4.99 / $4.79 + $0.0049 start; supplier add-on $2.99 | 966 | 97.2% | 5 (4) | 12-02 |
| 1688 image search | [crawleast/1688-image-search-scraper](https://apify.com/crawleast/1688-image-search-scraper) | community | search $5.00; detail $4.50 / $4.05; $0.01 run fee | 546 | 99.6% | 5 (1) | 12-01 |
| Alibaba.com | [piotrv1001/alibaba-listings-scraper](https://apify.com/piotrv1001/alibaba-listings-scraper) | community | $3.00 (+$2.00 detail) | 158 | 91.2% | 5.0 (3) | 11-29 |
| Alibaba.com | [zen-studio/alibaba-scraper](https://apify.com/zen-studio/alibaba-scraper) | community | $4.99 / $4.79 | 345 | 93.3% | 5 (1) | 12-03 |
| CJ Dropshipping | [muhammetakkurtt/cj-dropshipping-scraper](https://apify.com/muhammetakkurtt/cj-dropshipping-scraper) | community | $4.99 / $4.00 + $0.001 start | 49 | 100% (594 runs) | 5 (1) | 10-31 |
| Temu | [crw/temu-products-scraper](https://apify.com/crw/temu-products-scraper) | community | $10.00 | 266 | 99.2% | 5 (2) | 12-01 |
| Temu | [amit123/temu-products-scraper](https://apify.com/amit123/temu-products-scraper) | community | $9.00 | 50 | 99.9% | 3.51 (7) | 11-13 |
| TikTok Shop | [pro100chok/tiktok-shop-scraper-usage](https://apify.com/pro100chok/tiktok-shop-scraper-usage) | community | $2.00 / $1.60 + residential proxy billed separately | 366 | 96.7% | 5 (1) | 12-02 |
| TikTok Shop | [pratikdani/tiktok-shop-search-scraper](https://apify.com/pratikdani/tiktok-shop-search-scraper) | community | $15 / $12 + $0.002 start | 215 | 100% | 3.37 (4) | 06-12 |
| TikTok Shop | [unseenuser/TikTok-Shop-Scraper](https://apify.com/unseenuser/TikTok-Shop-Scraper) | community | $4.50 | 233 | 99.9% | 5.0 (5) | 11-14 |
| TikTok Shop sales trend | [memo23/tiktok-shop-sales-scraper](https://apify.com/memo23/tiktok-shop-sales-scraper) | community | $2.00; sales-trend event $4.00; $0.005 start | 8 | 97.0% | 5 (1) | 11-28 |
| Shopify stores | [autofacts/shopify](https://apify.com/autofacts/shopify) | community | $1.00 / $0.90 | 171 | 88.5% | 4.19 (7) | 11-29 |
| Shopify stores | [trovevault/shopify-products-scraper](https://apify.com/trovevault/shopify-products-scraper) | community | $0.90 / $0.85 + $0.001 start | 158 | 99.3% | 5 (8) | 11-26 |
| eBay sold listings | [caffein.dev/ebay-sold-listings](https://apify.com/caffein.dev/ebay-sold-listings) | community | $4.00 / $3.50 | 1,047 | 95.8% | 4.38 (14) | 12-02 |
| Walmart | [automation-lab/walmart-scraper](https://apify.com/automation-lab/walmart-scraper) | community | search $4.60 / $4.00; detail $6.96 / $6.05 | 171 | 97.5% | none | 12-01 |
| Walmart details | [e-commerce/walmart-product-detail-scraper](https://apify.com/e-commerce/walmart-product-detail-scraper) | unverified (account "e-commerce") | $5.00 / $4.30 | 91 | 96.4% | 2.61 (9) | 11-05 |
| Etsy | [automation-lab/etsy-scraper](https://apify.com/automation-lab/etsy-scraper) | community | $2.70 / $2.70 + $0.00475 start | 252 | 98.3% | 5 (2) | 11-28 |
| Etsy | [epctex/etsy-scraper](https://apify.com/epctex/etsy-scraper) | community | $3.40 / $3.37 + platform usage | 214 | 81.0% | 4.20 (16) | 12-03 |

**Amazon: bestsellers and movers**
- junglee/amazon-bestsellers supports Best Sellers, Movers & Shakers, New Releases, Most Wished and Most Gifted lists on .com, .co.uk, .de, .fr, .es, .it. Fields: `position`, `category`, `categoryUrl`, `name`, `price`, `currency`, `numberOfOffers`, `url`, `thumbnail`. Cap is 100 per category, default crawl depth two subcategory levels. The input schema says URLs must contain "bestsellers"-type strings while the documented Movers/New Releases examples do not, so those need testing — [Actor page](https://apify.com/junglee/amazon-bestsellers)
- Movers & Shakers rank-change fields: arcadium returns `rankChangePercent`, `salesRank`, `salesRankYesterday` — [arcadium](https://apify.com/arcadium/amazon-products). Alternatives are vncntlabs/amazon-best-sellers (`salesRankChangePercent`; its listing warns Amazon sometimes shows no movers at all; only 5 u30) — [vncntlabs](https://apify.com/vncntlabs/amazon-best-sellers.md)

**Amazon: demand signal "bought in past month"**
- junglee/Amazon-crawler returns title, ASIN, brand, price, listPrice, stars, starsBreakdown, reviewsCount, seller, stock, `bestsellerRanks`, variants; neither its page nor its input schema documents a "bought in past month" field. Limitations: search can cap at 7 pages; captcha solving works well only on .com, and BSR/attributes can be missing — [page](https://apify.com/junglee/amazon-crawler), [input schema](https://apify.com/junglee/amazon-crawler/input-schema)
- automation-lab/amazon-scraper returns `boughtPastMonth` (e.g. "4K+ bought in past month"), numeric `boughtPastMonthMin`, price, listPrice, rating, reviewCount, isSponsored, searchPosition, badges, `bestSellerRank`; 10 marketplaces; search URLs/keywords only, about 300 products per keyword; `seller` always empty, `brand` usually empty — [page](https://apify.com/automation-lab/amazon-scraper)
- arcadium returns numeric `boughtPastMonth` on search rows only; no product pages or reviews — [page](https://apify.com/arcadium/amazon-products)
- delicious_zebu details returns `recent_purchases` (the "X bought in past month" label, if shown), `best_sellers_rank`, `other_sellers` (offer count and from-price), buy-box `seller_name` — [page](https://apify.com/delicious_zebu/amazon-product-details-scraper)

**Amazon: reviews**
- junglee reviews: at most about 100 reviews per star rating (about 500 per product best case); Free plan limited to 1 product URL and 10 reviews. Fields: ratingScore, reviewTitle, reviewDescription, isVerified, variant, reviewImages, etc. — [page](https://apify.com/junglee/amazon-reviews-scraper)

**AliExpress**
- piotrv1001 search: `totalSoldCount` (exact units), `totalSold`, `price`, `originalPrice`, `rating`, `position`, `searchResultTotal`, `isChoice`, `shipFrom`, `listedAt`. No seller fields; about 3,600 products per term/sort; price is often the new-shopper Welcome Deal (`isNewShopperPrice`), original price often inflated; some cards lack order count — [page](https://apify.com/piotrv1001/aliexpress-listings-scraper)

**1688 / Alibaba / CJ / Temu**
- zen-studio 1688: `quantityPrices` tiers, `minOrderQuantity`, `orderCount` (30-day), `saledCount` (period unstated), supplier verification and trade scores, `dropship.enabled`, and with add-on `consignPrice`. Needs CN residential proxy. Free-plan preview: up to 20 results/run for the first 25 runs, first keyword only. `returnRate` is actually repeat-customer rate — [page](https://apify.com/zen-studio/1688-wholesale-scraper)
- At least one 1688 listing (scrapers-hub/1688-scraper) states its current build returns sample data; do not use it — [listing](https://apify.com/scrapers-hub/1688-scraper)
- CJ Actor: `productId`, `sku`, `title`, `priceMin/Max` (USD), `variants[]` with price and weight, supplier scores, per-warehouse `inventory[]`, `shipping.options[]` (carrier, days, price; only when `shippingTo` is set); no account needed — [page](https://apify.com/muhammetakkurtt/cj-dropshipping-scraper)
- Temu (crw): `sales_num`, `sales_tip`; US only; 10-100 items per run; per-account concurrency limit that can change without notice — [page](https://apify.com/crw/temu-products-scraper)

**TikTok Shop**
- pro100chok: `salesVolume` (lifetime "Sold X"), current/original price, discount, variant price/stock, `estimatedGmv` (an estimate: price x units); markets US, SG, MY, TH, VN, PH only; max 199 products per keyword; sort works only on US — [page](https://apify.com/pro100chok/tiktok-shop-scraper-usage)
- memo23 advertises lifetime units, estimated revenue, units/day and growth % from its own daily archive; US only (vendor claim, low usage) — [API description](https://apify.com/memo23/tiktok-shop-sales-scraper)

**Shopify / eBay / Walmart / Etsy / generic**
- autofacts/shopify: title, brand, tags, variants (SKU, price, stock status); real `quantityAvailable` only for stores that publish it (+$1.00/1k products); prices are integers in minor units; a run can succeed with zero results — [page](https://apify.com/autofacts/shopify)
- eBay sold: `soldPrice`, `endedAt`, `totalPrice`, shipping, bids, seller feedback; 1-90 day window (default 30); for Best Offer sales `soldPrice` is the asking price; up to 6 keywords per run — [page](https://apify.com/caffein.dev/ebay-sold-listings)
- Walmart (automation-lab): price, wasPrice, availability, rating, reviewCount, seller, badges; no sales-volume field listed; US only; aggressive bot detection, recovery not guaranteed; about 40/page, 25 pages max — [page](https://apify.com/automation-lab/walmart-scraper)
- Etsy (automation-lab): with `enrichListingDetails`: `sellerSales` (shop total), `favorites`, `inCartCount` (capped "20+"), rare `boughtInLast24Hours`; only about 55-70% of rows get details and refused rows are still charged; residential proxy recommended — [page](https://apify.com/automation-lab/etsy-scraper)
- apify/e-commerce-scraping-tool covers Amazon, Walmart, eBay, Alibaba, AliExpress, Etsy, Shopify and other stores (Temu not mentioned); returns price, availability, rating, review count, seller, reviews; no sales or "bought in past month" data documented — [page](https://apify.com/apify/e-commerce-scraping-tool)

### Inferences
- For demand evidence the usable direct signals are: Amazon `boughtPastMonth` (bucketed floor), AliExpress `totalSoldCount`, TikTok Shop `salesVolume`, 1688 `orderCount`, eBay sold listings, Temu `sales_num`, Etsy shop sales. Walmart and the generic Apify tool give price/competition only (no sales field documented).
- The "official" junglee product Actor alone would not give the agent monthly-demand evidence; pair it with, or replace it by, a search Actor that parses the badge.
- Sold counts are lifetime or bucketed. To get velocity, the agent should store daily snapshots and take differences.
- Wrap each marketplace behind an adapter with a fallback Actor ID, because community Actor prices and behaviour change often (many pricing records above started within the last 1-3 months).
- Check for zero-row / all-null results as a failure, since run success does not imply data.

### Gaps
- No Actor was run, so field presence, accuracy and match quality are unverified (README claims only).
- Output fields were not individually checked for: santamaria, alfalfa, axesso, zen-studio AliExpress/Alibaba, devcake, piotrv1001 Alibaba/AliExpress details, crawleast, trovevault, epctex Etsy, e-commerce Walmart, amit123, pratikdani, unseenuser.
- "Maintained by Apify" for junglee rests on a search result and the page crediting "Junglee (Apify)"; community status of others is inferred from the account name.
- Actor-level monthly rental prices: every shortlisted Actor was pay-per-event. Whether rental pricing is formally retired was not verified.

## How is Apify billed, and how is an Actor called from Python?

### Takeaway
Billing is a monthly plan whose fee doubles as usage credit (Free $5, Starter $19), with most marketplace Actors charging per event/result. Call them with `apify-client` or the `run-sync-get-dataset-items` REST endpoint (300 s limit), always setting a max charge.

### Cited Findings
- Plans: Free $0 with $5 usage; Starter $19/mo ($17 annual) with $19; Scale $199 ($179) with $199; Business $999 ($899) with $999. Store discount tiers: none / Bronze / Silver / Gold. Free access is blocked once credit is used; unused credit expires monthly — [pricing](https://apify.com/pricing)
- Compute unit (1 GB-hour): $0.20 Free/Starter, $0.16 Scale, $0.13 Business. Max concurrent runs 5 / 32 / 128 / 256. Residential proxy $8/GB on Free/Starter, $7.50 Scale, $7 Business — [pricing](https://apify.com/pricing)
- Pay-per-event: the developer defines charged events; most include platform usage but some bill it separately. Pay-per-usage bills only platform resources. Store discounts are optional per Actor owner. A max charge can be set per pay-per-event run and is never exceeded — [docs](https://docs.apify.com/platform/actors/running/actors-in-store)
- Endpoint: `POST https://api.apify.com/v2/actors/{user}~{name}/run-sync-get-dataset-items`; returns 408 if the run exceeds 300 s; token required (401 without); query params `timeout`, `maxItems` (caps charged items for pay-per-result, does not guarantee returned count), `maxTotalChargeUsd`; 402 for plan limit/insufficient usage — [API reference](https://docs.apify.com/api/v2/act-run-sync-get-dataset-items-post)
- Python: `pip install apify-client`; `client = ApifyClient(TOKEN); run = client.actor('user/name').call(); client.dataset(run.default_dataset_id).list_items()`; async variant `ApifyClientAsync` — [client docs](https://docs.apify.com/api/client/python/docs)

### Inferences
- Suggested call shape (not executed): `await ApifyClientAsync(token).actor("automation-lab/amazon-scraper").call(run_input={...})`, then read the default dataset. `run_input` keys differ per Actor and must be taken from each input schema.
- The current docs show attribute access (`default_dataset_id`); older apify-client releases returned dicts (`run["defaultDatasetId"]`), so pin the version.
- The project's product_research agent is async-style Python, so the async client fits; long Actor runs should use `call()`/start-and-poll rather than the 300 s sync endpoint.

### Gaps
- The pricing page did not spell out overage billing rules on paid plans once the included credit is used.
- Dataset/storage charges for reading results were not checked (likely small).

## Which 2-4 Actors are the minimum viable set, and what would 20 runs/day cost?

### Takeaway
Minimum set: (1) Amazon bestsellers/movers for discovery, (2) Amazon search with "bought in past month" for demand/competition/price, (3) AliExpress search for orders and sourcing price, (4) CJ for fulfilment cost and shipping. At 20 runs/day this is roughly $240-360/month if lean and cached, or about $860/month if every run pulls large result sets.

### Cited Findings
- Unit prices used (Starter tier): junglee bestsellers $0.005/row; santamaria bestsellers $0.0009; automation-lab Amazon search $0.0014 + $0.001/run; AliExpress search $0.0025; CJ $0.004; axesso reviews $0.0015; TikTok Shop pro100chok $0.0016; eBay sold $0.0035; 1688 $0.00479 + $0.0049/run — [Apify public API, per-Actor, e.g.](https://api.apify.com/v2/acts/junglee~amazon-bestsellers), [store listing](https://api.apify.com/v2/store?search=aliexpress)

Recommended set:
1. [junglee/amazon-bestsellers](https://apify.com/junglee/amazon-bestsellers) (cheaper fallback santamaria)
2. [automation-lab/amazon-scraper](https://apify.com/automation-lab/amazon-scraper) (cheaper fallback arcadium; ASIN detail via delicious_zebu)
3. [piotrv1001/aliexpress-listings-scraper](https://apify.com/piotrv1001/aliexpress-listings-scraper)
4. [muhammetakkurtt/cj-dropshipping-scraper](https://apify.com/muhammetakkurtt/cj-dropshipping-scraper) (or zen-studio 1688 if factory price/MOQ matters more)

### Inferences
Assumptions: 20 runs/day x 30 = 600 runs/month; Starter-tier prices; start fees mostly negligible; no retries.

- Heavy scenario, per run: 100 bestseller rows $0.50 + 250 Amazon search rows (5 candidates x 50) $0.355 + 150 AliExpress rows $0.375 + 50 CJ rows $0.20 = about $1.43/run, **about $858/month**.
- Lean scenario: cache discovery once a day (10 categories x 100 rows = 1,000 rows/day: $150/month with junglee, $27 with santamaria) shared by all runs; per run 3 candidates: 60 Amazon rows $0.085 + 60 AliExpress rows $0.15 + 30 CJ rows $0.12 = about $0.355/run = $213/month. **Total about $240 (santamaria) to $365 (junglee) per month.**
- Optional add-ons per month at 600 runs: Amazon reviews 300/run = $270; eBay sold 60/run = $126; 1688 30/run = about $89; TikTok Shop 60/run = about $58 plus residential proxy.
- Caching by keyword/ASIN for 24-72 h across SaaS users should cut these materially; costs scale linearly with users otherwise.
- Plan choice: Free ($5) covers only a few heavy runs and some Actors restrict free users; Starter ($19) is enough for development; at $200+/month, Scale ($199, Silver discounts, cheaper CU/proxy) is the natural tier.

### Gaps
- Real row counts per run depend on the agent design and were assumed.
- Proxy surcharges for Actors that bill usage separately (pro100chok, epctex Etsy) cannot be estimated without test runs.

## What are the legal and ToS risks?

### Takeaway
Scraping these marketplaces is against at least Amazon's terms, Apify places legal responsibility on the customer, and case law is unsettled. Treat it as a contract/blocking/continuity risk, collect only public product data, and avoid logins and personal data.

### Cited Findings
- Amazon's Conditions of Use exclude "data mining, robots, or similar data gathering and extraction tools" from the licence, which terminates on non-compliance (wording confirmed only through a search result pointing to a copy on an Amazon subdomain; amazon.com returned 503) — [Conditions of Use copy](https://digprjsurvey.amazon.com/csad/help/node/GLSBYFE9MGKKQXXM)
- Apify Actor Terms: the user must ensure use of Actor output complies with law and third-party IP rights and must verify output before consequential decisions — [Actor terms](https://docs.apify.com/legal/actor-terms-and-conditions)
- Apify Acceptable Use Policy prohibits actions that unduly burden servers and activities contravening laws or third-party rights; Apify may block users/Actors without notice — [AUP](https://docs.apify.com/legal/acceptable-use-policy)
- Apify's own guidance: scraping public data is legal in its view, avoid personal data and IP; site terms can ban scraping (vendor opinion, not legal advice) — [help article](https://help.apify.com/en/articles/6980905-is-web-scraping-legal)
- Amazon v. Perplexity: Ninth Circuit vacated the preliminary injunction on 4 August 2026; contract-based claims tied to the Conditions of Use continue, with a motion to dismiss filed 13 October 2026 (status after that not found). The case concerns an AI agent using logged-in accounts, not public-page scraping — [Ropes & Gray](https://www.ropesgray.com/en/insights/alerts/2026/08/tool-or-intruder-what-amazon-v-perplexity-means-for-agentic-ai-and-the-cfaa), [The Fashion Law](https://www.thefashionlaw.com/amazons-ai-shopping-battle-puts-website-terms-to-the-test/)

### Inferences
- A SaaS reselling scraped data has more exposure than a one-off researcher; avoid re-publishing product images, descriptions and review text (copyright), and strip reviewer identities (GDPR).
- Operational risk is the more likely one: anti-bot changes (Walmart, Etsy, Movers & Shakers gaps) break Actors, so graceful degradation and "data unavailable" reporting are needed rather than letting the LLM fill gaps.
- Official APIs (covered by the other researcher) should be preferred where they provide equivalent data.

### Gaps
- ToS texts of AliExpress, 1688/Alibaba, TikTok Shop, Temu, eBay, Walmart, Etsy and CJ were not reviewed.
- No jurisdiction-specific analysis (EU or Azerbaijan) was done.
