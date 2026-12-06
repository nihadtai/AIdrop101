> **Köhnəlib (5 dekabr 2026).** Bu sənəd Agent 1-in məhsulu LLM rəyi ilə seçdiyi dövrə aiddir. İndi Agent 1 radar datasından qalib məhsul balı ilə seçir:
> - [tools/winning_score.py](../tools/winning_score.py): sütunlar, süzgəclər və namizəd seçimi;
> - [tools/scoring_data.py](../tools/scoring_data.py): Google Trends və CJ datası;
> - [tools/source_1688.py](../tools/source_1688.py): 1688 şəkil axtarışı;
> - [config/radar_sources.json](../config/radar_sources.json): çəkilər, hədlər və Apify büdcəsi;
> - [config/economics.json](../config/economics.json): Agent 1 və Agent 2 üçün ortaq maya modeli.
>
> Apify-dan yalnız Google Trends və 1688 actor-ları işlədilir (FREE plan, $5-lıq dövr). Amazon, TikTok və Facebook Ads actor-ları qoşulmayıb, ona görə aşağıdakı xərc hesabı ($0.57/run) aktual deyil.

 # Agent 1-i təxmindən çıxarıb fakta bağlayın

Birinci növbədə **artıq kodda olan CJ Dropshipping API-ni** Agent 1-ə bağlayın (maya və çatdırılma), sonra Apify-dan üç Actor qoşun: `automation-lab/amazon-scraper` (qiymət, tələb), `apidojo/tiktok-scraper` (viral siqnal) və `apify/google-trends-scraper` (trend istiqaməti). İkinci dalğada `automation-lab/facebook-ads-library` (reklam rəqabəti) və `piotrv1001/aliexpress-listings-scraper` (sifariş sayı, ikinci mənbə qiyməti) əlavə olunur, `lergassy/tiktok-shop-top-products-scraper` isə sonraya qalır. Mənim hesablamama görə birinci beş Actor **pool-dan gəlməyən hər run üçün təxminən $0.57**, ayda 600 belə run olsa təxminən **$340** edir. API qoşmaq tək başına kifayət deyil: indi bütün ballar və marja LLM təxminidir, zənginləşdirmə isə reytinqdən sonra baş verir, ona görə yeni data kodda sıralamadan əvvəl işlənməlidir. Heç bir Actor və API bu araşdırmada işə salınmayıb, yəni sahələr, keyfiyyət və uyğunlaşdırma dəqiqliyi sınaqla təsdiqlənməlidir. Plan Gemini Search Grounding-dən asılı deyil, o, billing qoşulmadığı üçün sönülü qalır.

## Agent 1 hazırda faktla yox, LLM rəyi ilə seçir

`research_score` dörd rəqəmin cəmidir (`trend_score`, `problem_solving_score`, `viral_potential`, marja əmsalı) və **dördünü də LLM özü yazır** ([kod](../agents/product_research.py#L332-L340)). "Marja ən azı 3x" şərti yalnız prompt-dadır, kod onu yoxlamır ([kod](../agents/product_research.py#L403)). Bu əmsal sonra Agent 2-də təklif olunan satış qiymətini təyin edir ([kod](../agents/sourcing.py#L46-L63)). Uydurulmuş rəqəmin birbaşa pula çevrildiyi yol budur.

Giriş datası da adından zəifdir. "TikTok" aləti məhsul trendi əvəzinə bir sabit kurator hesabının statistikasını və hashtag linklərini qaytarır ([kod](../tools/rapidapi_tiktok.py#L80-L154)). "Google Trends" aləti əslində Google News başlıqlarıdır ([kod](../tools/trend_tools.py#L249-L271)). Meta Ad Library sadəcə axtarış linkidir ([kod](../agents/product_research.py#L274-L277)). System prompt modelə canlı Google Search Grounding-in aktiv olduğunu deyir, halbuki o sönülüdür ([kod](../agents/product_research.py#L390-L392)).

Real mənbə iki öz scraper-inizdir (Amazon rank səhifələri və Shopify `products.json`), amma Amazon snapshot-larında **480 məhsulun yalnız 238-nin qiyməti var** ([data](../data/radar/amazon/)). Qiymət uyğunlaşdırması da səhv edir: bazada saxlanmış nümunədə əl ilə işləyən tərəvəz doğrayana 8 fincanlıq food processor-un $28.48 qiyməti yazılıb (`data/orders.db`, [uyğunlaşdırma kodu](../tools/trend_tools.py#L182-L208)). Tələb həcmi, rəqabət, maya, çatdırılma və təchizatçı datası Agent 1-də ümumiyyətlə yoxdur.

Buna görə "işi tam görmək" burada o deməkdir ki, hər namizəd üçün tələb, trend, viral siqnal, rəqabət, bazar qiyməti, maya, çatdırılma və düzgün şəkil mənbə linki və tarixlə gəlsin.

## Qoşulma ardıcıllığı: əvvəl CJ, sonra beş Actor

| Sıra | Nə qoşulur | Hansı boşluğu bağlayır | Qiymət (Apify Starter tarifi) | Kodda yeri |
|---|---|---|---|---|
| 0 | CJ Dropshipping API 2.0 (birbaşa) | maya, çatdırılma, stok, şəkil | pulsuz kvota | yeni `_attach_supplier_cost()`, `search_cj_products_live` + `calculate_cj_freight` |
| 1 | [`automation-lab/amazon-scraper`](https://apify.com/automation-lab/amazon-scraper) | bazar qiyməti, `boughtPastMonth`, rating, rəy sayı | $1.40/1000 sətir + $0.001 start | `_attach_market_price` əvəzinə |
| 1 | [`apidojo/tiktok-scraper`](https://apify.com/apidojo/tiktok-scraper) | baxış, like, share, bookmark, yükləmə tarixi | ~$0.30/1000 post | `search_tiktok_trends` və namizəd zənginləşdirməsi |
| 1 | [`apify/google-trends-scraper`](https://apify.com/apify/google-trends-scraper) | axtarış trendi, rising queries | $5/1000 nəticə | `search_google_trends` gövdəsi |
| 2 | [`automation-lab/facebook-ads-library`](https://apify.com/automation-lab/facebook-ads-library) | aktiv reklamlar, reklamın yaşı, rəqabət | $0.50/1000 reklam + $0.005 start | `meta_ads_url` bloku, `search_meta_ad_library` |
| 2 | [`piotrv1001/aliexpress-listings-scraper`](https://apify.com/piotrv1001/aliexpress-listings-scraper) | `totalSoldCount`, AliExpress qiyməti | $2.50/1000 sətir | CJ yanında ikinci mənbə |
| 3 | [`lergassy/tiktok-shop-top-products-scraper`](https://apify.com/lergassy/tiktok-shop-top-products-scraper) | TikTok Shop satış **təxmini** | $2.70/1000 + $0.025 start, minimum 25 sətir | yalnız shortlist üçün |

**CJ yeni vendor deyil.** `CJ_API_KEY` slotu artıq var, axtarış və freight funksiyaları yazılıb ([kod](../tools/cj_dropshipping_tool.py#L183-L264)), sadəcə Agent 1 onları çağırmır. Pulsuz baza gündə 50,000 baldır: siyahı sorğusu 50, detal 10, freight 10 bal tutur ([CJ qaydaları](https://developers.cjdropshipping.com/en/api/api2/standard/points.html)), yəni 8 namizədlik run-dan gündə təxminən 89 dənə sığır. Açarın işlədiyi yoxlanılmayıb. İkinci dərəcəli mənbəyə görə CJ 30 gün sifariş məbləği olmayan hesabın API girişini ləğv edə bilər ([CJ limitləri](https://developers.cjdropshipping.com/en/api/start/limit.html), **təsdiqlənməyib**). Bunu CJ ilə dəqiqləşdirin.

**Amazon Actor-u** `boughtPastMonth` və `boughtPastMonthMin` qaytarır, bu isə birbaşa tələb siqnalıdır. Onun `seller` sahəsi həmişə boş, `brand` isə adətən boş olur ([səhifə](https://apify.com/automation-lab/amazon-scraper)). TikTok Actor-unda sorğu başına minimum 10 post tələb olunur və pulsuz hesab demo rejimindədir ([README](https://apify.com/apidojo/tiktok-scraper.md)). Google Trends dəyərləri 0-100 aralığında nisbi rəqəmlərdir, son dövr natamam ola bilər ([README](https://apify.com/apify/google-trends-scraper.md)). Mütləq axtarış həcmi lazımdırsa, DataForSEO Google Ads datası 1000-ə qədər keyword üçün task başına $0.06-0.09-dur ([qiymət](https://dataforseo.com/pricing/keywords-data/google-ads)).

**Reklam üçün Apify seçimi hədəf ölkəyə bağlıdır.** Layihədə default `target_country` "US"-dir ([kod](../webapp.py#L228)). Meta-nın rəsmi `ads_archive` API-si EU-ya çatmayan reklamları yalnız siyasi və sosial mövzular üçün qaytarır ([Meta sənədi](https://developers.facebook.com/docs/graph-api/reference/ads_archive/)). TikTok-un reklam kitabxanası da yalnız ABŞ-da göstərilən kampaniyaları əhatə etmir ([TikTok](https://support.tiktok.com/en/account-and-privacy/personalized-ads-and-data/commercial-content-library)). Hədəf EU və ya UK olarsa, mövcud `META_ACCESS_TOKEN` ilə pulsuz rəsmi API-ni əvvəlcə sınayın.

### Run başına $0.57, pool isə hesabı azaldır

| Komponent | Fərz edilən həcm (bir run) | Run | Ayda 600 run |
|---|---|---|---|
| Amazon | 8 namizəd × 20 sətir | $0.225 | ~$135 |
| TikTok | 8 × 30 post | $0.071 | ~$43 |
| Google Trends | 8 nəticə (1 termin = 1 nəticə fərzi) | $0.040 | ~$24 |
| **1-ci dalğa** | | **$0.34** | **~$202** |
| Meta reklam | top 3 × 50 | $0.080 | ~$48 |
| AliExpress | top 3 × 20 | $0.150 | ~$90 |
| **1-ci + 2-ci dalğa** | | **$0.57** | **~$340** |

Bunlar siyahı qiymətlərindən öz hesablamamdır: 20 run/gün fərziyyədir, retry və ayrıca proxy xərci daxil deyil, LLM xərci də sayılmayıb. Agent 1 pool-dan 3 məhsul tapanda heç bir alət çağırmır ([kod](../agents/product_research.py#L427-L472)), ona görə real xərc yalnız "təzə" run-lardan yaranır: ayda 150 belə run təxminən $85 edir. TikTok Shop əlavəsi bir sorğu (25 sətir) üçün run başına təxminən $0.09-dur. Apify Starter planı $19-dur və $19 istifadə krediti verir, istifadə olunmayan kredit yanır, xərc $199-a yaxınlaşanda Scale planı məntiqlidir ([Apify qiymətləri](https://apify.com/pricing)).

## Data reytinqdən əvvəl daxil olmalıdır

Hazırda `_sanitize_urls` məhsullar seçilib sıralanandan sonra onları bəzəyir ([kod](../agents/product_research.py#L626-L632)). Axın belə dəyişməlidir: 8-10 namizəd toplanır, yaxşı olar ki, LLM yaddaşından deyil, radar və bestseller siqnallarından, sonra yeni `_enrich_candidate()` datanı çəkir, `_research_score()` ölçülmüş dəyərləri ballayır və yalnız bundan sonra top 3 seçilir. Xərci azaltmaq üçün Amazon, TikTok və Trends bütün namizədlərə, CJ, Meta və AliExpress isə ilkin süzgəcdən keçənlərə tətbiq edilsin. Yekun sıralama maya gəldikdən sonra aparılsın. Marja `bazar qiyməti / (maya + çatdırılma)` kimi kodda hesablanmalı və 3x-dən aşağı olanlar rədd edilməlidir. LLM balları qala bilər, amma "rəy" kimi işarələnməlidir.

Texniki tərəfdən layihədə hələ Apify kodu yoxdur ([settings](../config/settings.py#L46-L108)). `settings.py`, `.env.example` və dashboard açar siyahısına ([kod](../webapp.py#L2323)) `APIFY_TOKEN` əlavə edin, adapteri isə məsələn `tools/apify_adapter.py` faylında yazın. Kitabxana `apify-client`-dir, async variantı `ApifyClientAsync` adlanır ([sənəd](https://docs.apify.com/api/client/python/docs)). Hər run-a maksimum xərc qoyun (REST-də `maxTotalChargeUsd`). `run-sync-get-dataset-items` endpoint-i 300 saniyədən uzun run-da 408 qaytarır ([API sənədi](https://docs.apify.com/api/v2/act-run-sync-get-dataset-items-post)). Actor ID-ləri və vahid qiymətlər config-də saxlanmalı, versiya pin edilməlidir. Hər Actor-un `run_input` açarları fərqlidir və input schema-dan götürülməlidir.

Hər yeni sahə LLM schema-sından kənarda, `source`, `source_url`, `fetched_at` ilə saxlanmalıdır. Nəticələri keyword və ölkə üzrə 24-72 saat cache edin. Boş nəticəni uğursuzluq sayın və istifadəçiyə "data yoxdur" göstərin, boşluğu LLM doldurmasın. Trend sürəti və baxış artımı tarixçə tələb edir, ona görə öz gündəlik snapshot-larınızı toplayın. Ən böyük texniki risk uyğunlaşdırmadır: CJ və ya Amazon nəticəsinin həmin məhsul olduğu yoxlanmasa, yeni API-lər də yanlış marja verəcək.

API-dən asılı olmayan düzəlişləri paralel edin: Amazon kateqoriya slug-larını düzəldin ([scheduler](../webapp.py#L2542-L2576), [config](../config/radar_sources.json)), snapshot-lara köhnəlmə limiti qoyun, "Google Trends" və "TikTok Shop" etiketlərini və saxta grounding iddiasını çıxarın, qiymət və sübutu təsdiq mesajında göstərin ([kod](../workflows/pipeline.py#L62-L76)).

## Alternativlər: nəyi Apify-sız almaq olar

| Ehtiyac | Alternativ | Qərar |
|---|---|---|
| CJ | [`muhammetakkurtt/cj-dropshipping-scraper`](https://apify.com/muhammetakkurtt/cj-dropshipping-scraper), $4/1000 | lazım deyil, rəsmi API pulsuzdur |
| Amazon və trend | [DataForSEO](https://dataforseo.com/pricing/merchant/amazon-api): 100 nəticəlik SERP $0.0015-0.0033, minimum $50 depozit (depozit ikinci mənbədəndir) | xeyli ucuzdur, paralel sınayın. `boughtPastMonth` qaytarıb-qaytarmadığı **yoxlanılmayıb** |
| Amazon tarixçəsi | [Keepa](https://revenuegeeks.com/software/keepa/api), €49/ay-dan (ikinci mənbə) | sonrakı mərhələ |
| AliExpress | rəsmi [Dropshipping API](https://openservice.aliexpress.com/) | müraciət edin, kodda inteqrasiya var, `.env`-də açar yoxdur. Şərtlər yoxlanılmayıb |
| Bazar qiyməti | [eBay Browse](https://developer.ebay.com/develop/get-started/api-call-limits), gündə 5000 çağırış | faydalı əlavə, production üçün əlavə lisenziya tələb olunur (limit və şərt **təsdiqlənməyib**) |
| Video marağı | [YouTube Data API](https://developers.google.com/youtube/v3/determine_quota_cost), gündə 100 axtarış | pulsuz, ikinci dərəcəli |
| Amazon rəsmi API | [PA-API 5 deprecated](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/paapiv5-deprecation) | yeni SaaS üçün praktik deyil |
| Google Trends rəsmi | [alpha, müraciətlə](https://developers.google.com/search/apis/trends) | müraciət edin, buna güvənməyin |

Ehtiyat Actor-lar da hazır olsun: Amazon üçün [`arcadium/amazon-products`](https://apify.com/arcadium/amazon-products), TikTok üçün [`clockworks/tiktok-scraper`](https://apify.com/clockworks/tiktok-scraper) (təxminən 10 dəfə baha), Meta üçün rəsmi [`apify/facebook-ads-scraper`](https://apify.com/apify/facebook-ads-scraper) ($5/1000). Öz Amazon radarınız işlədikcə ayrıca bestseller Actor-u almayın. O sınsa, [`junglee/amazon-bestsellers`](https://apify.com/junglee/amazon-bestsellers) Movers & Shakers və New Releases-i də dəstəkləyir.

TikTok Creative Center "Top Products" bölməsinə güvənməyin: üçüncü tərəf mənbələri onun bağlandığını yazır, rəsmi elan isə tapılmayıb ([novoads](https://novoads.ai/en/blog/tiktok-creative-center), **təsdiqlənməyib**). Helium 10 MCP yalnız $279-359/ay Diamond planındadır ([qiymət](https://helium10.com/pricing/)), onun datasının SaaS daxilində istifadəsinə icazə verilməsi isə ayrıca yoxlanmalıdır.

### Açıq risklər

Apify "rəsmi icazə" demək deyil. TikTok şərtləri avtomatik skriptlərlə data toplamağı ([ToS](https://www.tiktok.com/legal/page/row/terms-of-service/en)), Meta isə yazılı icazəsiz avtomatik toplamanı qadağan edir ([şərtlər](https://www.facebook.com/legal/automated_data_collection_terms)). Apify nəticələrin qanuniliyini və yoxlanmasını istifadəçinin üzərinə qoyur ([Actor şərtləri](https://docs.apify.com/legal/actor-terms-and-conditions)). Yalnız açıq datanı toplayın, öz cookie və session token-inizi verməyin, istifadəçi adlarını saxlamayın, başqasının şəkil və videolarını öz kontentiniz kimi yaymayın. Bu, hüquqi rəy deyil.

Tövsiyə olunan Actor-ların əksəriyyəti community Actor-larıdır, qiymət və davranışları qısa müddətdə dəyişə bilər. Rəy sayı da azdır: məsələn, Amazon Actor-unun 5.0 reytinqi cəmi bir rəyə əsaslanır ([səhifə](https://apify.com/automation-lab/amazon-scraper)). Qiymətlər 2026-12-03 vəziyyətidir. Heç bir mənbə "qazanan məhsul" üçün təsdiqlənmiş ədədi hədd vermir, reklamın uzun müddət işləməsi də mənfəətin sübutu deyil, yalnız dolayı siqnaldır.

## Nəticə

İlk addım bahalı abunə deyil, **kiçik sınaqdır**: 20-30 real namizəd götürüb CJ və birinci dalğanın üç Actor-unu işlədin, sonra üç şeyi əl ilə ölçün: tapılan listing eyni məhsuldurmu, sahələr nə qədər doludur, bir namizəd neçəyə başa gəlir. DataForSEO-nu eyni siyahıda yoxlamaq Amazon xərcinin kəskin azalıb-azalmayacağını göstərəcək. Uyğunlaşdırma etibarlı çıxmasa, növbəti işiniz yeni API yox, şəkil və atribut əsaslı eyniləşdirmə olmalıdır.

Data qoşulandan sonra Agent 1-in vədi də dəyişməlidir: "viral məhsul tapdım" əvəzinə "bu sübutlarla bu namizədi təklif edirəm". Ballama çəkiləri başlanğıcda fərziyyə olacaq, ona görə hansı təsdiqlənmiş məhsulun həqiqətən satıldığını qeyd edin və çəkiləri öz nəticələrinizə görə kalibrləyin. Dashboard-dakı "0 Apify Xərci" nişanını da dəyişməyi unutmayın ([kod](../templates/dashboard.html#L1001)).
