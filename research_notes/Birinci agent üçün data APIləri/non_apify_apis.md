# Non-Apify data APIs for Agent 1 (product research) — status checked 2026-12-03

## Which non-Apify APIs exist, what do they give, what do they cost, and what does access require?

### Takeaway
No single API covers all evidence types. Demand, competition, price, sourcing cost, images and ad activity need 4-6 sources. Cheap and reliable today: CJ API, eBay Browse, YouTube Data API, Meta Ad Library (EU/UK only for commercial ads), Google Ads Keyword Planner, DataForSEO (pay-as-you-go) and Keepa (paid); Amazon's official APIs, Google Trends alpha, TikTok, Reddit and the product-spy tools are gated.

### Cited Findings

Label key: [O] = vendor/official page opened or official domain in results; [S] = secondary source or search summary only, verify before budgeting.

#### FREE (no per-call fee)

**CJ Dropshipping API 2.0** (sourcing cost, images, inventory, shipping)
- Free base of 50,000 points/day (reset 00:00 UTC) plus 100 points per $1 of order volume (max of last 3 months). Costs: product list 50 pts; product detail 10; inventory 10; freight calculation 10. Rules apply from 2026-06-01 (new users) / 07-01 (older users) [O] — [CJ points rules](https://developers.cjdropshipping.com/en/api/api2/standard/points.html)
- Product list V2 returns sellPrice, nowPrice, discount, bigImage, listedNum, warehouse inventory counts; product query returns sellPrice, suggestSellPrice, image set, variants with prices/dimensions/weight, per-country inventory [O] — [CJ product docs](https://developers.cjdropshipping.com/en/api/api2/api/product.html)
- Token lasts 180 days, header CJ-Access-Token — [CJ auth](https://developers.cjdropshipping.com/en/api/api2/api/auth.html) [S]
- IP limit: current page says 10 req/s per IP; a mirror says 30 req/s for non-login interfaces. Accounts with zero CJ transaction amount for 30 consecutive days may have API access revoked (error 1600014) [S] — [CJ limits](https://developers.cjdropshipping.com/en/api/start/limit.html)

**AliExpress Open Platform (Dropshipping API)**
- Register as developer, create an app, wait for review (about 2-5 working days reported) [S] — [Webkul guide](https://webkul.com/blog/?p=457776), [SDK readme](https://unpkg.com/ae_sdk@0.6.0/README.md)
- Separate Affiliate API (product data) and Dropship API; some products may require business documentation; order placement may need extra verification [S] — [Zuplo guide](https://zuplo.com/learning-center/aliexpress-api-guide.md)
- Official portal: [openservice.aliexpress.com](https://openservice.aliexpress.com/) (not opened). No fee, rate limit or field list verified.

**eBay Browse API** (market price, competing listings, images)
- Default 5,000 calls/day; higher limits via Application Growth Check; Buy APIs require an additional license for production [S, search of official tables; direct fetch returned 403] — [eBay API call limits](https://developer.ebay.com/develop/get-started/api-call-limits)
- Marketplace Insights API (sold-item history, up to 90 days) is a limited release for approved developers only — [Marketplace Insights overview](https://www.developer.ebay.com/api-docs/buy/marketplace-insights/overview.html)

**YouTube Data API v3** (organic video demand signal)
- Default 10,000 units/day; search.list costs 1 unit but has its own bucket of 100 calls/day; videos.list costs 1 unit from the general pool [O] — [Quota cost page](https://developers.google.com/youtube/v3/determine_quota_cost). Some cached/translated copies of this page still show search.list = 100 units.
- Higher quota requires a compliance audit — [Quota and audits](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits)

**Meta Ad Library API (ads_archive)** (ad activity)
- Official rule: "Ads that did not reach any location in the EU will only return if they are about social issues, elections or politics." Graph API v27.0; keyword search; filters by country, ad_type, active status [O] — [ads_archive reference](https://developers.facebook.com/docs/graph-api/reference/ads_archive/)
- Fields for all returned ads: id, creation time, creative bodies/titles/captions/descriptions, delivery start/stop, ad_snapshot_url, page_id, page_name, languages, publisher_platforms. EU-delivered ads add eu_total_reach and beneficiary_payers; UK & EU add target ages/gender/locations and reach breakdown. spend and impressions are political/issue ads only [O] — [ArchivedAd reference](https://developers.facebook.com/docs/graph-api/reference/archived-ad/)
- No image/video file field is in the field list; creative is viewed via ad_snapshot_url (same reference).
- Access: identity and location confirmation at facebook.com/ID (separate from developer account verification), a few days [S]; about 200 calls/hour reported [S] — [ShortsIntel guide](https://www.shortsintel.com/guides/meta-ad-library-api), [Bookdown chapter](https://bookdown.org/paul/apis_for_social_scientists/facebook-ad-library-api.html)
- Conflict: one vendor blog (April 2026) claims commercial ads have no API path at all — [AdMapix](https://www.admapix.com/blog/ad-intelligence/meta-ads-library-api-developers). The official reference above indicates EU-reaching ads are returned.

**Google Ads API — Keyword Planner** (search volume, competition, CPC)
- Explorer access blocks KeywordPlanService / KeywordPlanIdeaService; Basic or Standard required. Basic = 15,000 operations/day and requires Google Cloud brand verification. Standard's keyword-research permissible use is for tools that help create and manage Google Ads campaigns [O] — [Access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels)
- Basic applications are now automated and reviewed within minutes after brand verification [S, search of official blog] — [New onboarding, Sept 2026](https://developers.google.com/ads/blog/posts/2026/09/new-onboarding-experience-for-google-ads-api?hl=en)

**Google Trends API (alpha)**
- Still alpha, application only; 5-year rolling window; daily/weekly/monthly/yearly; region breakdowns; consistently scaled data. No quotas or pricing published [O] — [Trends API page](https://developers.google.com/search/apis/trends)

**Amazon Creators API (PA-API 5 successor)**
- PA-API 5 is deprecated; calls return HTTP 403 AccessDeniedException [O] — [Deprecation notice](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/paapiv5-deprecation). Dates reported as 2026-04-30 and 2026-05-15 [S].
- Requires an approved Associates account with 10 qualified sales in the trailing 30 days; access lost after 30 days without qualifying sales — [Creators API error codes](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/troubleshooting/error-codes-and-messages) [S]
- Starts at 1 request/s and 8,640/day for first 30 days, then scales with shipped revenue — [API rates](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/concepts/api-rates) [S]

**Amazon SP-API**
- Private apps need a Professional selling account (individual not eligible); public apps need a website, Appstore listing and architecture review — [SP-API registration](https://developer-docs.amazon.com/sp-api/docs/sp-api-registration-overview) [S]
- The announced 2026 developer fees ($1,400/yr + usage) were cancelled "at this time" [S] — [Fivetran](https://www.fivetran.com/blog/no-walled-gardens-amazon-reversed-its-seller-partner-api-fees), [PPC Land](https://ppc.land/amazon-drops-sp-api-fees-after-developer-pushback)

**TikTok Commercial Content API / Research API**
- Product page: anyone with a TikTok for Developers account can apply, applicants may be in any country, reply targeted in 2 working days; data only from EU countries for now; ad fields: published date, last seen date, targeting, number of people who saw the ad, advertiser metadata; search by advertiser or keyword [O] — [TikTok CCAPI](https://developers.tiktok.com/products/commercial-content-api)
- Conflict: secondary guide says access is limited to academic/non-profit researchers and coverage is EEA + UK, CH, Türkiye — [DEV guide](https://dev.to/odeeb/the-tiktok-ad-library-api-a-developers-honest-guide-to-the-dsa-commercial-content-library-5446); see also [supported countries doc](https://developers.tiktok.com/docs/en/commercial-content-api-supported-countries) (not opened)
- Research API is for researchers in US/EEA/UK/CH under non-commercial terms; not usable for a SaaS [S] — [research data assessment](https://netlab-eco-ufrj.github.io/data_not_found/chapters/appendices/tiktok.html)

**Reddit Data API**
- Explicit approval required before any access; commercial use needs separate written permission [O domain, search] — [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy)
- Reported free non-commercial rate 100 queries/min; no published commercial price; 2-4 week review [S] — [Prowlo](https://prowlo.com/blog/reddit-data-api). One source claims no new public API requests from 2026-10-31 — [Imisofts](https://imisofts.com/blog/reddit-api-pricing/) (unverified)

#### FREE TIER + PAID

| API | Gives | Free | Paid | Limits / notes | Source |
|---|---|---|---|---|---|
| SerpApi [O] | Google/Shopping/Lens/Trends/Amazon etc. structured SERP | 250 searches/mo, 50/hr | $25/1k; $75/5k; $150/15k; $275/30k per month | 200/1,000/3,000/6,000 per hour | [pricing](https://serpapi.com/pricing.md) |
| SearchApi [O] | Same category of SERP engines | 100 requests (free trial credits), no card | $40/10k; $100/35k; $250/100k per month | max 20% of plan per hour; only successful searches billed | [pricing](https://www.searchapi.io/pricing) |
| Serper [O] | Google search, images, news, places, videos, shopping, autocomplete | 2,500 queries, no card | $50/50k ($1/1k); $375/500k; $1,250/2.5M | 50-300 QPS; credits expire after 6 months; prices excl. VAT | [serper.dev](https://serper.dev/) |
| Tavily [O] | LLM web search/extract | 1,000 credits/mo, no card | $30/4k; $100/15k; PAYG $0.008 | basic search 1 credit, advanced 2 | [credits](https://docs.tavily.com/documentation/api-credits) |
| Brave Search [O] | Independent web index | $5 credit/mo (about 1,000 searches), card required | $5/1k | 50 req/s, prepaid | [pricing](https://api-dashboard.search.brave.com/documentation/pricing) |
| Exa [O] | Semantic web search + contents | $10 credit reset monthly, no card | $4/1k (lite/instant), $7/1k (auto/fast), $12-15 deep | contents $1/1k pages | [pricing](https://exa.ai/pricing) |
| Gemini Grounding (currently OFF in project) [S] | Google-grounded answers with citations, not structured product data | 5,000 search requests/mo shared across Gemini 3+ | then $14/1k queries; token fees extra | billing setup status/eligibility of free quota without billing not verified | [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) |

#### PAID

**Keepa API** (Amazon history: price, sales rank, "bought in past month", offers)
- Entry €49/mo for 20 tokens/min; also €129 (60/min), €459, €879 (500/min), up to €11,099; no free API tier [S; official page not readable] — [RevenueGeeks](https://revenuegeeks.com/software/keepa/api)
- 1 token per ASIN, +6 per offer page; unused tokens expire after 60 min; monthlySold is null when Amazon shows no widget [S] — [Nexscope guide](https://www.nexscope.ai/blog/keepa-api-guide), [python docs](https://keepaapi.readthedocs.io/en/stable/product_query.html)
- Keepa Pro (about €29/mo, one source says €19) includes only 1 API token/min, enough for testing [S] — [RevenueGeeks pricing](https://revenuegeeks.com/software/keepa/pricing)

**Rainforest API** (Traject Data; live Amazon search/product/offers/bestsellers)
- Billed annually: $23/mo (500 credits), $83/mo (10,000), $375/mo (250,000), $1,000/mo (1M). Free trial exists [O] — [pricing](https://trajectdata.com/ecommerce/rainforest-api/pricing/)
- A secondary site reports ScraperAPI acquired Traject Data on 2026-04-30 [S] — [usagepricing](https://usagepricing.com/blueprint/scraperapi)

**DataForSEO** (Amazon Merchant, Google Shopping, SERP, Google Trends, Google Ads search volume)
- Pay-as-you-go, no subscription, $50 minimum top-up [S] — [Amazon API page](https://dataforseo.com/amazon-product-api)
- Amazon Products & Sellers: $0.0015 standard (up to 45 min), $0.003 priority, $0.0033 live per 100-result SERP; ASIN: $0.0015 / $0.003 / $0.005 [O] — [Merchant pricing](https://dataforseo.com/pricing/merchant/amazon-api)
- Google Ads search volume: $0.06 per task standard (1-3 h), $0.09 live; up to 1,000 keywords per task [O] — [Google Ads data pricing](https://dataforseo.com/pricing/keywords-data/google-ads)
- Google Trends Explore: $0.0027 standard / $0.011 live per task reported, possibly before the +22% increase of 2026-07-01 [S] — [Trends pricing](https://dataforseo.com/pricing/keywords-data/google-trends), [price update](https://dataforseo.com/update/pricing-update-in-dataforseo-apis)

**1688**
- Official open platform issues keys to approved developers/ISVs — [Developer agreement](https://terms.alicdn.com/legal-agreement/terms/suit_bu1_b2b/suit_bu1_b2b202002111645_28701.html); a third-party vendor says access is unavailable without a Chinese legal entity [S, commercial interest] — [OTCommerce](https://otcommerce.com/api-chinese-markeplace/)
- Third-party intermediaries: OTCommerce (same link), scraper APIs such as [Decodo](https://decodo.com/scraping/web/1688-scraper-api) and [Oxylabs](https://oxylabs.io/products/scraper-api/ecommerce/1688). Prices not verified.

**Product-research / ad-spy tools with API or MCP**
- Helium 10: MCP connector only on Diamond ($359/mo, $279/mo yearly); KB says 1,000 calls/mo included, +500 for $50. Covers Amazon (13 markets listed), Walmart US, TikTok Shop US. Helium 10's blog says no metered calls (conflict) — [KB](https://kb.helium10.com/hc/en-us/articles/51580564409883-Getting-Started-with-Helium-10-MCP), [pricing](https://helium10.com/pricing/)
- Jungle Scout: API/MCP appears enterprise/quote-only; no public 2026 price [S] — [RevenueGeeks MCP list](https://revenuegeeks.com/amazon/mcp-servers)
- SellerSprite: API subscriptions $99-$3,999/mo, bought via email [S] — [RevenueGeeks](https://revenuegeeks.com/software/sellersprite/api)
- Kalodata: API in Enterprise tier / sales contact [S] — [Creatify](https://creatify.ai/de/blog/kalodata-pricing-plans-and-what-you-ll-actually-pay-in-2026)
- PiPiADS: API tied to Enterprise, custom quote (up to about $900/mo reported) [S] — [Affninja](https://affninja.com/pipiads-pricing/), [Vantaige](https://vantaige.io/zh/ai-tool/pipiads)
- Minea: API reported as enterprise feature [S] — [Vantaige](https://vantaige.io/zh/ai-tool/minea)
- EchoTik: TikTok Shop data API (products, shops, creators, videos, live), 100 test requests reported, no published price [S, vendor] — [EchoTik](https://www.echotik.live/blog/echotik-tiktok-data-api/)
- Winning Hunter: no public API found — [review](https://koala-apps.io/blog/winning-hunter-everything-you-need-to-know/)

#### Legal / vendor risk
- Google sued SerpApi over scraping; the DMCA claims were dismissed on 2026-07-20 with leave to amend in part; the ruling did not declare scraping lawful, and later status is uncertain — [SerpApi statement](https://serpapi.com/blog/google-v-serpapi-the-court-granted-our-motion-to-dismiss/), [Search Engine Roundtable](https://www.seroundtable.com/google-loses-again-against-serpapi-42508.html), [PPC Land](https://ppc.land/google-faces-21-day-deadline-to-save-its-dmca-case-against-serpapi/)

### Inferences
- Evidence coverage map: demand = Keepa (rank, monthlySold), DataForSEO/Google Ads volume, Trends, YouTube; competition = DataForSEO/Keepa offers, eBay Browse, SERP Shopping, Meta advertiser count; price = SERP Shopping, eBay, Keepa; sourcing cost = CJ (primary), AliExpress DS (second); images = CJ image set, eBay, SERP; ad activity = Meta (EU/UK), optionally TikTok CCAPI or a spy tool.
- US-only commercial Meta ads cannot be obtained through the official API. EU/UK ad activity is only a proxy for US demand; the agent should label it as such.
- CJ's free 50,000 points/day equals about 1,000 list calls or 5,000 detail/freight calls, far above early-stage needs. The 30-day zero-transaction revocation rule is a real risk for a research-only integration; it should be confirmed with CJ and a fallback kept.
- Amazon official APIs are impractical for a new SaaS (sales threshold or Professional seller account, and affiliate/seller-purpose terms), so Keepa/DataForSEO/Rainforest are the realistic Amazon sources.
- DataForSEO's current Amazon Products price ($0.0015) is consistent with the +50% July 2026 increase already being applied, but this was not stated on the page.
- The repo's .env.example already has CJ_API_KEY and META_ACCESS_TOKEN slots, so those two are likely the cheapest next integrations to verify (integration code not inspected).
- Google Keyword Planner use inside a product-research SaaS may not fit the Ads API's permitted-use rules; DataForSEO search volume is the lower-friction alternative.
- Every datum should be stored with source URL, timestamp and marketplace/country so that the LLM only summarizes real evidence and never generates numbers.

### Gaps
- No vendor page confirmed Keepa pricing; official Keepa API docs could not be read.
- AliExpress DS method list, fields, quotas, and eligibility for the developer's country not verified.
- Official 1688 registration rules for foreigners and third-party 1688 API prices not verified; no 1688 image-search API confirmed.
- eBay Browse limit not read directly (403).
- Meta rate limit and identity-confirmation country eligibility not confirmed from Meta (the API landing page returned 403). The developer's actual country is unknown, so regional availability could not be checked for any service.
- YouTube/Google Ads/Trends regional restrictions not checked.
- Google Shopping per-call price at DataForSEO, and Serper's credits per shopping query, not verified.
- Alibaba.com official APIs, Walmart, Etsy APIs were outside the requested list and not researched.

## What are the best low-budget and full stacks for Agent 1, and what do they cost per month?

### Takeaway
Low budget: about $0 fixed to start, or one $50 DataForSEO top-up lasting months. Full: roughly $200-350/month without spy tools (Keepa + DataForSEO + SERP + web search), about $500-750+/month if Helium 10 Diamond or enterprise ad-spy APIs are added.

### Cited Findings
- Free building blocks: CJ 50,000 points/day — [CJ](https://developers.cjdropshipping.com/en/api/api2/standard/points.html); eBay Browse 5,000/day — [eBay](https://developer.ebay.com/develop/get-started/api-call-limits); YouTube 10,000 units/day with 100 searches — [Google](https://developers.google.com/youtube/v3/determine_quota_cost); Serper 2,500 free — [Serper](https://serper.dev/); SerpApi 250/mo — [SerpApi](https://serpapi.com/pricing.md); Tavily 1,000/mo — [Tavily](https://docs.tavily.com/documentation/api-credits); Exa $10/mo — [Exa](https://exa.ai/pricing)
- Paid unit prices used in estimates: Keepa €49 / €129 [S] — [RevenueGeeks](https://revenuegeeks.com/software/keepa/api); DataForSEO $0.0015-0.005 per Amazon request — [DataForSEO](https://dataforseo.com/pricing/merchant/amazon-api); $0.06-0.09 per 1,000-keyword volume task — [DataForSEO](https://dataforseo.com/pricing/keywords-data/google-ads); SerpApi $75/$150 — [SerpApi](https://serpapi.com/pricing.md); Serper $50/50k — [Serper](https://serper.dev/); Tavily $30 — [Tavily](https://docs.tavily.com/documentation/api-credits); Helium 10 Diamond $279-359 — [Helium 10](https://helium10.com/pricing/)

### Inferences
All figures below are my estimates, excluding LLM tokens, taxes, FX and any Apify spend.

**Stack A — zero budget (MVP): $0/month**
- CJ API (cost, shipping, stock, images) + eBay Browse (market price, competitor count) + Serper free 2,500 (Google Shopping/images; one-time pool) or SerpApi 250/mo + Tavily 1,000/mo or Exa $10/mo (web evidence) + YouTube (interest) + Meta Ad Library API (EU/UK ads).
- Limits: no real search volume, no Amazon sales history, no US ad data; SERP free pools are only enough for testing (e.g. at about 5 SERP calls per product, 2,500 covers about 500 products).

**Stack B — low budget (recommended): about $0-60/month**
- Stack A + DataForSEO $50 top-up (Amazon search/ASIN/sellers, Google Shopping, search volume, Trends) + Serper $50 pack only when the free pool runs out (valid 6 months, about $8/month averaged).
- Worked example, 1,500 candidate products/month: 1,500 Amazon Products SERPs + 1,500 ASIN calls in standard queue = about $4.50 (live mode about $12.45); 1,500 Trends tasks standard about $4-5; batched search volume under $1. So DataForSEO use is roughly $10-30/month and $50 lasts about 2-5 months.
- Optional: Keepa €49 (about $55-60) once Amazon history matters, making about $60-120/month.

**Stack C — full: about $250-350/month (no spy tools)**
- CJ + AliExpress DS API (free, after approval)
- Keepa €129 (60 tokens/min; about $140-150) or €49 to start
- DataForSEO about $30-60 usage
- SerpApi Developer $75 (or Serper $1/1k, much cheaper; keeps total near $200-250)
- Tavily $30 or Exa
- Meta + TikTok CCAPI (if approved) + YouTube + eBay + Google Trends alpha (if approved) at $0
- Rainforest ($83/mo annual) is optional and largely overlaps DataForSEO Amazon endpoints.

**Stack C+ — with premium intelligence: about $550-750+/month, or more**
- Add Helium 10 Diamond ($279-359; check that terms allow use inside a SaaS) and/or one enterprise ad/TikTok Shop API (EchoTik, PiPiADS, Kalodata, Minea; quote-only, possibly up to about $900).
- The only route found to US TikTok Shop / US ad-activity evidence outside Apify is via such third-party vendors.

**Integration order**
1. CJ (sourcing cost is mandatory evidence). 2. DataForSEO or Serper (price, competition). 3. Meta Ad Library (start identity confirmation early). 4. YouTube + eBay. 5. Keepa. 6. Apply in parallel for AliExpress DS, Google Trends alpha, TikTok CCAPI. Skip Reddit and Amazon official APIs for now.

**Caveat for a multi-tenant SaaS:** official platform APIs (eBay, Meta, YouTube, Amazon, Reddit) and spy-tool subscriptions have terms that may restrict redisplay, storage or resale of data; terms were not reviewed here.

### Gaps
- Real call volume of Agent 1 (products per run, runs per month, number of tenants) is unknown; costs scale with it.
- EUR/USD rate not verified; Keepa USD figures are approximate.
- Redisplay/resale terms of each API were not reviewed.
