# Apify social, search-trend and advertising actors for winning-product research (checked 2026-12-03)

## Which actors exist per source, and what do they cost, return and fail at?

### Takeaway
Every requested source has at least one live, non-deprecated Actor. "Official" (username `apify`) exists for Meta Ad Library, Google Trends, Google Search, Instagram and Reddit; I found no `apify/` actor for TikTok, Pinterest, YouTube or Google Shopping in the searches run, so those are community.

Reading the tables: price is USD per 1,000 results as **Free / Starter (Bronze)** tier. Users are total / last 30 days. All data comes from the public Apify API record for each actor (`https://api.apify.com/v2/acts/<user>~<name>`), read 2026-12-03. Store page = `https://apify.com/<user>/<name>`. Apify's `isDeprecated` was False for all actors listed.

### Cited Findings

**TikTok videos, hashtags, search, comments (all community)**

| Actor (store link) | Price /1k Free / Starter | Users total / 30d | Rating (reviews) | Modified |
|---|---|---|---|---|
| [clockworks/tiktok-scraper](https://apify.com/clockworks/tiktok-scraper) | $3.70 / $3.00 + $0.001 start; add-ons (date, popularity, sort filter) $1.00 each at Starter | 415,530 / 38,802 | 4.76 (371) | 2026-12-02 |
| [clockworks/tiktok-hashtag-scraper](https://apify.com/clockworks/tiktok-hashtag-scraper) | $3.00 / $2.00 | 22,729 / 2,357 | 4.92 (30) | 2026-12-02 |
| [clockworks/tiktok-video-scraper](https://apify.com/clockworks/tiktok-video-scraper) | $3.00 / $2.00 | 24,603 / 2,237 | 4.60 (35) | 2026-12-02 |
| [clockworks/tiktok-comments-scraper](https://apify.com/clockworks/tiktok-comments-scraper) | $1.25 / $1.00 | 59,615 / 7,361 | 4.73 (96) | 2026-12-02 |
| [apidojo/tiktok-scraper](https://apify.com/apidojo/tiktok-scraper) | $0.30 / $0.297 (pricing effective 2026-11-16) | 15,897 / 2,849 | 4.36 (30) | 2026-12-03 |

- Stats and prices — [API clockworks/tiktok-scraper](https://api.apify.com/v2/acts/clockworks~tiktok-scraper), [API hashtag](https://api.apify.com/v2/acts/clockworks~tiktok-hashtag-scraper), [API video](https://api.apify.com/v2/acts/clockworks~tiktok-video-scraper), [API comments](https://api.apify.com/v2/acts/clockworks~tiktok-comments-scraper), [API apidojo](https://api.apify.com/v2/acts/apidojo~tiktok-scraper)
- clockworks video fields: `playCount, diggCount, shareCount, collectCount, commentCount, createTimeISO, isAd, isSponsored, hasTikTokShopProduct, hashtags, authorMeta.fans, musicMeta, webVideoUrl`. Limits: popular sorting capped by TikTok at about 400-500 videos per profile; date filters only with Latest/Oldest; comment counts can differ from actual and reply extraction "is currently not guaranteed" — [clockworks README](https://apify.com/clockworks/tiktok-scraper.md)
- apidojo fields: `title, views, likes, comments, shares, bookmarks, hashtags, uploadedAt, channel{followers...}, video, song`. Limits: minimum 10 posts per query, no comments, no single post URLs; free accounts are demo mode (5 runs/month, 10 items each) — [apidojo README](https://apify.com/apidojo/tiktok-scraper.md)
- 30-day run success, clockworks/tiktok-scraper: 6.42M of 6.58M (about 98%) — [API](https://api.apify.com/v2/acts/clockworks~tiktok-scraper)

**TikTok Creative Center (trends, top ads, top products; all community)**

| Actor | Price /1k Free / Starter | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [data_xplorer/tiktok-trends](https://apify.com/data_xplorer/tiktok-trends) | $1.50 / $1.00 + $0.025 start | 2,863 / 850 | 5.0 (5) | 2026-12-01 |
| [codebyte/tiktok-creative-center-top-ads](https://apify.com/codebyte/tiktok-creative-center-top-ads) | $2.50 / $2.00 + analytics $1.50 + $0.001 start | 1,011 / 433 | none | 2026-10-16 |
| [datapeak/tiktok-creative-center](https://apify.com/datapeak/tiktok-creative-center) | ad $1.50, trend $1.00 (flat) | 1,185 / 360 | none | 2026-07-18 |

- Prices/stats — [API data_xplorer](https://api.apify.com/v2/acts/data_xplorer~tiktok-trends), [API codebyte](https://api.apify.com/v2/acts/codebyte~tiktok-creative-center-top-ads), [API datapeak](https://api.apify.com/v2/acts/datapeak~tiktok-creative-center)
- data_xplorer returns hashtags (rank, posts, views, trend direction, 0-100 daily curve, top creators; 27 countries; 7/30/90 days) and top videos (views, engagement rate, 6s view-through; only US, JP, VN, TH, ID). No login needed. It states Creative Center no longer shows its songs and creators trend lists. No products — [README](https://apify.com/data_xplorer/tiktok-trends.md)
- codebyte fields: `ad_title, brand_name, ctr, cost, like, industry_key, objective_key, video_info`; optional `landing_page, comment, share, keyword_list` and per-second `retain_ctr/retain_cvr`. Only ads whose advertisers authorized display appear — [README](https://apify.com/codebyte/tiktok-creative-center-top-ads.md)
- **Creative Center "Top Products" status is doubtful.** Third-party guides report that Top Products and Keyword Insights links redirected to the Creative Center home (one test dated 2026-10-18) or are absent from signed-out navigation; I found no official TikTok announcement — [novoads](https://novoads.ai/en/blog/tiktok-creative-center), [soku](https://soku.ai/blog/tiktok-creative-center), [stackmatix](https://www.stackmatix.com/blog/tiktok-creative-center-guide) (seen only as search summary; which guide says which was not checked)
- Actors that still advertise Creative Center Top Products (not verified as working): [seibs.co/tiktok-trending-products](https://apify.com/seibs.co/tiktok-trending-products), [burbn/tiktok-trending-products-scraper](https://apify.com/burbn/tiktok-trending-products-scraper), [doliz/tiktok-creative-center-scraper](https://apify.com/doliz/tiktok-creative-center-scraper) (needs your login cookie)

**TikTok Shop sales (the practical substitute for "top products"; community)**

| Actor | Price | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [lergassy/tiktok-shop-top-products-scraper](https://apify.com/lergassy/tiktok-shop-top-products-scraper) | product $3.00 / $2.70 per 1k + $0.025 start; with analytics $72 / $70 per 1k; min 25 billed rows per input (from 2026-11-23) | 1,113 / 624 | 5.0 (2) | 2026-12-01 |
| [pro100chok/tiktok-shop-scraper-usage](https://apify.com/pro100chok/tiktok-shop-scraper-usage) | $2.00 / $1.60 per 1k (effective 2026-11-22) | 1,459 / 366 | 5.0 (1) | 2026-12-02 |

- Prices/stats — [API lergassy](https://api.apify.com/v2/acts/lergassy~tiktok-shop-top-products-scraper), [API pro100chok](https://api.apify.com/v2/acts/pro100chok~tiktok-shop-scraper-usage)
- lergassy fields: `revenue, unitsSold, avgSellingPrice, revenueGrowthPercent, videoRevenue, liveRevenue, commissionRatePercent, rank, launchDate`; 15 markets (US, GB, ID, TH, VN, PH, MY, SG, JP, MX, DE, IT, FR, ES, BR). Revenue and units are **estimates**; keyword search is loose; free plan limited to cached data — [README](https://apify.com/lergassy/tiktok-shop-top-products-scraper.md)
- Marketplace researcher may overlap on TikTok Shop; pro100chok output fields were not verified.

**TikTok Ad Library (community)**

| Actor | Price | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [lexis-solutions/tiktok-ads-scraper](https://apify.com/lexis-solutions/tiktok-ads-scraper) | $0.49 per 1k; from **2026-12-11** adds $0.006 "challenge solved" event | 1,973 / 518 | 4.92 (18) | 2026-12-02 |
| [s-r/tiktok-ads-library](https://apify.com/s-r/tiktok-ads-library) | $3.00 per 1k | 397 / 121 | none | 2026-11-20 |

- Prices/stats — [API lexis](https://api.apify.com/v2/acts/lexis-solutions~tiktok-ads-scraper), [API s-r](https://api.apify.com/v2/acts/s-r~tiktok-ads-library). lexis 30-day success about 81% (31,727 of 39,109) — same API
- lexis fields: `adId, advertiserName, adText, adLandingUrl, adVideoUrl, adImpressions, adEstimatedAudience, adStartDate, adEndDate, targetingByLocation/Age/Gender, status`; max 84 ads per search (split date ranges for more) — [README](https://apify.com/lexis-solutions/tiktok-ads-scraper.md)
- TikTok's library covers ads shown to users in the EEA, Switzerland and UK; **US-only campaigns do not appear** — [TikTok help](https://support.tiktok.com/en/account-and-privacy/personalized-ads-and-data/commercial-content-library). Some third parties also list Türkiye (conflict, unresolved).

**Meta / Facebook Ad Library**

| Actor | Price | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [apify/facebook-ads-scraper](https://apify.com/apify/facebook-ads-scraper) (official) | $5.80 / $5.00 per 1k; e-commerce enrichment add-on $5.70 / $3.20 | 59,880 / 11,833 | 3.99 (59) | 2026-12-03 |
| [automation-lab/facebook-ads-library](https://apify.com/automation-lab/facebook-ads-library) | $0.50 / $0.50 per 1k + $0.005 start (effective 2026-11-30) | 9,293 / 4,032 | 4.46 (3) | 2026-12-01 |
| [igolaizola/facebook-ad-library-scraper](https://apify.com/igolaizola/facebook-ad-library-scraper) | $0.75 / $0.50 per 1k + start $0.0075 / $0.005; detail fetch extra $0.50 per 1k | 4,997 / 656 | 3.91 (11) | 2026-11-27 |

- Prices/stats — [API apify](https://api.apify.com/v2/acts/apify~facebook-ads-scraper), [API automation-lab](https://api.apify.com/v2/acts/automation-lab~facebook-ads-library), [API igolaizola](https://api.apify.com/v2/acts/igolaizola~facebook-ad-library-scraper). 30-day success about 99% for apify and automation-lab.
- Official actor fields: `startDate, endDate, isActive, collationCount, collationId, reachEstimate, spend, currency`; `reachEstimate`/`spend` are null in samples; `onlyTotal` returns total ad count per page/URL without the individual ads; results appear only at the end of a run — [README](https://apify.com/apify/facebook-ads-scraper.md)
- automation-lab: keyword/page/URL input; start/end dates, variation grouping, destination URL, creatives; optional EU reach breakdowns — [API readme summary](https://api.apify.com/v2/acts/automation-lab~facebook-ads-library)
- Meta shows all active ads; EU-delivered ads are archived for one year after last impression; spend/reach is provided for political/issue ads — [Meta Transparency](https://transparency.meta.com/researchtools/ad-library-tools). Third parties say commercial ads outside the EU have no spend or reach data — [ShortsIntel guide](https://www.shortsintel.com/guides/meta-ad-library-api.md)

**Google Trends**

| Actor | Price | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [apify/google-trends-scraper](https://apify.com/apify/google-trends-scraper) (official) | $6.00 / $5.00 per 1k results (effective 2026-11-06) | 22,281 / 4,136 | 4.21 (33) | 2026-11-30 |
| [data_xplorer/google-trends-trending-now](https://apify.com/data_xplorer/google-trends-trending-now) | $1.00 / $0.75 per 1k + $0.02 start | 711 / 160 | 5.0 (2) | 2026-12-01 |

- Prices/stats — [API apify](https://api.apify.com/v2/acts/apify~google-trends-scraper), [API data_xplorer](https://api.apify.com/v2/acts/data_xplorer~google-trends-trending-now)
- Fields: `interestOverTime_timelineData[time, value, isPartial]`, `interestBySubregion`, `interestByCity`, `relatedQueries_top/rising`, `relatedTopics_top`. Values are 0-100; latest period may be partial; Google rate limits mentioned — [README](https://apify.com/apify/google-trends-scraper.md)
- Google's own Trends API was announced 2025-07-24 as a limited alpha — [Google Search Central](https://developers.google.com/search/blog/2025/07/trends-api). Current (Dec 2026) status not verified.

**Google Search / Shopping**

| Actor | Price | Users total / 30d | Rating | Modified |
|---|---|---|---|---|
| [apify/google-search-scraper](https://apify.com/apify/google-search-scraper) (official) | per SERP page $4.50 / $2.50 per 1k; paid-ads add-on $6.50 / $5.00 per 1k | 248,290 / 27,941 | 4.66 (219) | 2026-12-01 |
| [damilo/google-shopping-apify](https://apify.com/damilo/google-shopping-apify) | $3.50 per 1k | 1,713 / 328 | 4.59 (5) | 2026-11-19 |
| [automation-lab/google-shopping-scraper](https://apify.com/automation-lab/google-shopping-scraper) | $3.40 per 1k + $0.01 start | 885 / 271 | none | 2026-12-02 |

- Prices/stats — [API search](https://api.apify.com/v2/acts/apify~google-search-scraper), [API damilo](https://api.apify.com/v2/acts/damilo~google-shopping-apify), [API automation-lab](https://api.apify.com/v2/acts/automation-lab~google-shopping-scraper)
- Search fields: `organicResults, paidResults, paidProducts` (shopping array, fields undocumented), `relatedQueries, peopleAlsoAsk`; about 10 results per page — [README](https://apify.com/apify/google-search-scraper.md)

**Pinterest trends (community)**
- [automation-lab/pinterest-trends-scraper](https://apify.com/automation-lab/pinterest-trends-scraper): $1.00 per 1k (Free and Starter) + $0.005 start; 703 / 142 users; 5.0 (1); modified 2026-12-03 — [API](https://api.apify.com/v2/acts/automation-lab~pinterest-trends-scraper)
- Reads Pinterest's public Trends endpoints: `term, rank, normalizedCount, weeklyChange, monthlyChange, yearlyChange, seasonalityScore`, keyword mode adds `history, forecast, relatedKeywords, audience`. Max 100 terms per list; relative 0-100; forecasts US-only; can break if endpoints change — [README](https://apify.com/automation-lab/pinterest-trends-scraper.md)

**Instagram (official)**
- [apify/instagram-scraper](https://apify.com/apify/instagram-scraper): $2.70 / $2.30 per 1k; 516,402 / 74,147 users; 4.68 (606) — [API](https://api.apify.com/v2/acts/apify~instagram-scraper)
- [apify/instagram-hashtag-scraper](https://apify.com/apify/instagram-hashtag-scraper): $2.60 / $2.30 per 1k; 171,342 / 25,715 users; 3.49 (91) — [API](https://api.apify.com/v2/acts/apify~instagram-hashtag-scraper)
- Hashtag fields: caption, hashtags, timestamp, likes, comments count; reels add views/plays/shares. `likesCount` = -1 when hidden; free usage covers only first page; posts or reels per run, not both — [README](https://apify.com/apify/instagram-hashtag-scraper.md)

**YouTube Shorts (community)**
- [streamers/youtube-shorts-scraper](https://apify.com/streamers/youtube-shorts-scraper): $4.00 / $3.00 per 1k; 73,638 / 889 users; 4.35 (22) — [API](https://api.apify.com/v2/acts/streamers~youtube-shorts-scraper). **Channel input only, no keyword search** — [README](https://apify.com/streamers/youtube-shorts-scraper.md)
- For keyword discovery use [streamers/youtube-scraper](https://apify.com/streamers/youtube-scraper): $4.00 / $3.00 per 1k; 218,919 / 18,522; 4.06 (198) — [API](https://api.apify.com/v2/acts/streamers~youtube-scraper)

**Reddit**
- [apify/reddit-scraper](https://apify.com/apify/reddit-scraper) (official): post $4.00 / $3.50, comment $3.20 / $2.90 per 1k + $0.001 start; 1,329 / 721; 5.0 (6); 30-day success about 86% — [API](https://api.apify.com/v2/acts/apify~reddit-scraper)
- [harshmaur/reddit-scraper](https://apify.com/harshmaur/reddit-scraper): $2.00 / $1.80 per 1k + $0.02 start; 25,392 / 6,125; 4.66 (42) — [API](https://api.apify.com/v2/acts/harshmaur~reddit-scraper)
- [trudax/reddit-scraper-lite](https://apify.com/trudax/reddit-scraper-lite): $1.80 / $1.53 per 1k from 2026-12-03 (was $4.00 / $3.80); 55,846 / 7,043; 4.35 (40); **only 71,154 of 1,073,365 runs succeeded in 30 days (about 7%)** — [API](https://api.apify.com/v2/acts/trudax~reddit-scraper-lite). Search needs your Reddit `sessionToken`, with account-block risk — [README](https://apify.com/trudax/reddit-scraper-lite.md)

**Platform plans**
- Free $0 ($5 usage), Starter $19 (includes $19 usage, Bronze discount), Scale $199 (Silver), Business $999 (Gold); unused credit does not roll over — [Apify pricing](https://apify.com/pricing)

### Inferences
- Use `apidojo/tiktok-scraper` for bulk video stats (about 10x cheaper than clockworks); keep clockworks as fallback and for comments and the `hasTikTokShopProduct` flag.
- Several prices changed within the last six weeks, so the SaaS should keep actor IDs and unit prices in config and set a per-run maximum charge.

### Gaps
- No actor was run; output quality, field fill rates and current working status are unverified beyond run statistics and READMEs.
- Whether some pay-per-event actors also bill platform usage separately was not checked per actor (trudax's page says it does).
- `clockworks` is often treated as Apify-affiliated; I did not verify that and label it community.
- Output fields not checked for: datapeak, s-r, igolaizola, shopping actors, harshmaur, apify/reddit-scraper, instagram-scraper, streamers/youtube-scraper, clockworks comments.

## Which signals predict demand and saturation, and which actor supplies each?

### Takeaway
No source found validates a numeric "winning product" threshold; the usable signals (ad longevity, active-ad count and its trend, search slope, view velocity, sales estimates, price compression) rest on vendor heuristics plus limited academic work. They should be scored together and calibrated on the SaaS's own outcomes.

### Cited Findings
- Academic: on about 20,000 TikTok influencer video ads, a product-engagement score predicted sales lift better than video popularity, influencer status or ad budget; effect stronger for impulse, hedonic and inexpensive products (Yang et al., Marketing Science 2025) — [INFORMS release](https://www.informs.org/News-Room/INFORMS-Releases/News-Releases/New-Research-Cracks-the-Code-on-Selling-Power-of-TikTok-Video-Ads), [paper PDF](https://marketing.wharton.upenn.edu/wp-content/uploads/2023/02/02.16.2023-Yang-Jeremy-PAPER.pdf) (seen via search summary)
- Academic: Google Trends data beat selected diffusion models for nowcasting new-product growth (iPhone/iPad cases) — [Chumnumpan et al., repository](https://kar.kent.ac.uk/73427); search-image trends helped forecast new fashion product sales — [arXiv 2109.09824](https://arxiv.org/pdf/2109.09824) (both via search summary; neither tests dropshipping goods)
- Vendor heuristic for saturation (3 or more together = dead for a new store): ad count up while fewer than 5% of active ads have run over 21 days; average price down 20%+ in 60 days; same creatives across many stores; flat or falling top-store revenue; "saw this cheaper" comments. Verdicts distinguish falling demand (dead) from rising demand with many sellers (crowded, still winnable) — [WinningHunter](https://winninghunter.com/blog/product-saturation-when-a-winner-is-dead)
- Vendor ad-longevity thresholds disagree: from 7 days up to 30+ days as a sign of profitability — [WinningHunter](https://winninghunter.com/blog/winning-product-criteria), [Adligator](https://adligator.com/blog/found-winning-dropshipping-products-weekend-facebook-ads), [TrendTrack](https://trendtrack.io/blog-post/how-to-find-trending-dropshipping-products) (search summary; threshold-to-vendor mapping not checked)

### Inferences
Signal to actor mapping (the formulas are my proposal, not validated):

| Signal | How to compute | Supplier |
|---|---|---|
| Ad longevity (proxy for profitability) | share of active ads older than 14/21/30 days from `startDate` + `isActive` | apify/facebook-ads-scraper or automation-lab/facebook-ads-library |
| Competition / saturation | number of distinct advertisers and active ads; week-over-week change; `collationCount` for creative scaling | same; `onlyTotal` on official actor for cheap counts |
| EU reach | ad reach for EU-delivered ads | Meta actors (EU), lexis TikTok ads (`adImpressions`) |
| Search demand slope and seasonality | linear slope of last 90 days vs 12-month baseline, excluding `isPartial`; rising queries | apify/google-trends-scraper |
| View velocity | views / hours since upload; and delta between two snapshots; number of new videos per week; share and bookmark rate | apidojo or clockworks TikTok |
| Purchase intent | share of comments like "where to buy", "link", "price"; complaints and "cheaper elsewhere" | clockworks/tiktok-comments-scraper |
| Actual sales (estimate) | units sold 7d/28d, revenue growth % | lergassy TikTok Shop |
| Price compression | median price over time | Google Shopping actors (or marketplace researcher's actors) |
| Hashtag momentum | trend direction and curve | data_xplorer/tiktok-trends |
| Seasonality, early interest (home, beauty, decor) | weekly/yearly change | Pinterest trends actor |

- Trend slopes and velocity need history, which means the SaaS must store its own snapshots and re-query tracked products on a schedule.
- Google Trends values are relative within one request, so compare products only in the same request or against a fixed anchor term.
- Long-running ads show an advertiser keeps paying, not that it is profitable; treat as a proxy.

### Gaps
- No peer-reviewed or controlled evidence found linking Meta ad longevity or active-ad count to product profitability.
- No evidence found for Pinterest, Instagram, YouTube or Reddit signals predicting dropshipping success.

## Which 2-4 actors form the minimum viable set, and what is the monthly cost at about 20 runs/day?

### Takeaway
Minimum: Meta ads + TikTok videos + Google Trends, about **$60/month**; adding TikTok Shop sales estimates as a fourth gives about **$110-115/month** (Starter tier unit prices, no caching).

### Cited Findings
- Unit prices used (Starter/Bronze): automation-lab FB $0.005 start + $0.0005/ad — [API](https://api.apify.com/v2/acts/automation-lab~facebook-ads-library); apidojo TikTok $0.000297/post — [API](https://api.apify.com/v2/acts/apidojo~tiktok-scraper); Google Trends $0.005/result — [API](https://api.apify.com/v2/acts/apify~google-trends-scraper); lergassy $0.025 start + $0.0027/product, 25-row minimum — [API](https://api.apify.com/v2/acts/lergassy~tiktok-shop-top-products-scraper); clockworks comments $0.001/comment — [API](https://api.apify.com/v2/acts/clockworks~tiktok-comments-scraper)
- Starter plan is $19/month with $19 included usage; unused credit expires — [Apify pricing](https://apify.com/pricing)

### Inferences
Assumptions: 600 runs/month (20 x 30); per run 100 Meta ads, 100 TikTok videos, 3 Trends terms (assuming one billed result per term).

| Component | Per run | Per month |
|---|---|---|
| 1. Meta ads (automation-lab) | $0.055 | $33 |
| 2. TikTok videos (apidojo) | $0.030 | $18 |
| 3. Google Trends (official) | $0.015 | $9 |
| **Core 3** | **$0.100** | **about $60** |
| 4. TikTok Shop sales (lergassy, 25 rows, no analytics) | $0.093 | about $56 |
| Optional: 100 TikTok comments (clockworks) | $0.100 | $60 |
| **Core 3 + Shop** | $0.19 | **about $115** |
| **All five** | $0.29 | **about $175** |

Alternatives that raise cost:
- Official apify Meta actor instead of automation-lab: 100 ads = $0.50/run, about $300/month.
- clockworks instead of apidojo for videos: 100 videos = about $0.30/run, about $180/month.
- Creative Center top ads (codebyte, 50 ads): about $0.10/run, about $60/month.

- Amounts are total usage; Starter's $19 counts toward them. Around $199 of usage the Scale plan becomes relevant.
- Cache by keyword and country for 24 hours and send comments/Shop only for shortlisted products to cut cost.
- Markets: for US targeting, Meta ads are the ad source (TikTok Ad Library does not cover US-only campaigns). For EU/UK, add lexis TikTok ads (100 ads about $0.05/run, about $29/month before the 2026-12-11 challenge fee).
- TikTok Shop data is only useful for the 15 supported markets.
- For a Free-plan prototype note apidojo's demo limits.

### Gaps
- Cost estimates are arithmetic from list prices; retries, minimum charges, residential proxy or platform usage billed separately, and the real definition of a Google Trends "result" were not verified.

## What are the legal and ToS risks?

### Takeaway
Scraping TikTok and Meta is contrary to their terms, and Google restricts automated access that violates machine-readable instructions; court outcomes on public-data scraping are mixed and fact-specific. This is not legal advice.

### Cited Findings
- TikTok terms: you may not "use automated scripts to collect information from or otherwise interact with the Services" — [TikTok ToS](https://www.tiktok.com/legal/page/row/terms-of-service/en)
- Meta: "You will not engage in Automated Data Collection without first obtaining Meta's express written permission" — [Meta Automated Data Collection Terms](https://www.facebook.com/legal/automated_data_collection_terms)
- Meta v. Bright Data (Jan 2024): Meta's terms did not bar logged-off scraping of public data; Meta later dropped the case. One district-court ruling — [TechCrunch](https://techcrunch.com/2024/01/24/court-rules-in-favor-of-a-web-scraper-bright-data-which-meta-had-used-and-then-sued), [TechCrunch follow-up](https://techcrunch.com/2024/02/26/meta-drops-lawsuit-against-web-scraping-firm-bright-data-that-sold-millions-of-instagram-records/)
- Google terms prohibit "using automated means to access content from any of our services in violation of the machine-readable instructions" such as robots.txt — [Google Terms](https://policies.google.com/terms)
- Google v. SerpApi: DMCA claims dismissed 2026-07-20 and the amended complaint dismissed 2026-11-09 with another chance to refile by about 2026-11-30; outcome of that deadline not found — [MediaPost](https://www.mediapost.com/publications/article/419346/judge-sides-against-google-in-scraping-battle-with.html), [Android Headlines](https://www.androidheadlines.com/2026/07/court-dismisses-google-lawsuit-against-serpapi-scraping.html)
- Reddit v. SerpApi/Perplexity: on 2026-07-31 the court largely denied motions to dismiss, so DMCA anti-circumvention claims proceed (not a merits verdict) — [MediaPost](https://www.mediapost.com/publications/article/416950/reddit-can-proceed-with-scraping-claims-against-perplexity.html), [Loeb summary](https://www.loeb.com/en/insights/publications/2026/08/reddit-v-serpapi-llc)

### Inferences
- Lower risk: logged-out public ad libraries and aggregated trend data. Higher risk: anything needing your own cookie or session token (doliz Creative Center, trudax Reddit search), which ties scraping to an account under the platform's terms and can get it banned. Avoid these.
- Comments, usernames and creator profiles are personal data (GDPR relevance for EU users); store aggregates or anonymized text.
- Do not redistribute scraped videos or ad creatives to SaaS users as your own content (copyright); link to the source instead.
- Operational risk: community actors can change price or break; define a fallback actor per source and show "data unavailable" rather than letting the agent's LLM fill gaps.

### Gaps
- Apify's own terms on customer responsibility, Pinterest and Instagram/YouTube specific clauses, and Reddit's Data API commercial terms were not checked.
- No jurisdiction-specific (e.g. Azerbaijan) analysis was done.
