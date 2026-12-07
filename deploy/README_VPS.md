# VPS-də işə salma: veb panel, Trend Radar və məhsul kataloqu

Bu sənəd layihəni Linux VPS-də (Ubuntu 24.04 LTS) üç `systemd` servisi kimi işə salmağı izah edir:

| Servis | Fayl | Nə edir |
|---|---|---|
| `ecommerce-web` | `deploy/systemd/ecommerce-web.service` | Veb panel (FastAPI, `uvicorn`). Pipeline-ı, gündəlik hesabatı və təchizat monitorunu işlədir |
| `ecommerce-radar` | `deploy/systemd/ecommerce-radar.service` | Radar worker (`tools/radar_worker.py`). Hər saat bir kateqoriyanı skan edir və klasterləri yeniləyir |
| `ecommerce-catalog` | `deploy/systemd/ecommerce-catalog.service` | Kataloq worker-i (`tools/catalog/worker.py`). Yeni Shopify mağazalarını tapır, onların kataloqunu oxuyur və kataloqu gündəlik təmizləyir. Bölmə 10-a baxın |

Panel `BACKGROUND_JOBS=worker` ilə işləyir. Bu halda radarı yalnız worker skan edir. İki proses eyni vaxtda skan etmir, çünki ortaq `data/radar/radar_cycle.lock` kilidi var. Paneldəki "skan et" düyməsi də bu kilidi yoxlayır: skan gedirsə, 409 cavabı qaytarır.

## 1. Server

- **Region: ABŞ** (məsələn, us-east). Amazon qiymətləri çatdırılma ölkəsinə görə göstərir. Azərbaycan və ya Almaniya IP-sində qiymətlərin çoxu gizli qalır, ona görə marja hesablanmır.
- **Ölçü: 2 vCPU, 4 GB RAM, 80 GB SSD** (məsələn, Vultr Regular Cloud Compute, $20/ay). Lokal ölçmələr:
  - panel boş vəziyyətdə 165 MB yaddaş tutur;
  - radar və kataloq worker-i 30 MB-dan başlayır, radarın yaddaşdakı indeksləri əlavə 62 MB tutur;
  - kataloqda məhsul başına təxminən 0.55 KB yer gedir: 1M məhsul tarixçə ilə birlikdə bir neçə GB edir.

  Plan nə vaxt böyüdülməlidir:
  - yaddaş istifadəsi müntəzəm 3 GB-ı keçir;
  - disk 60 GB-dan çox dolur;
  - Next.js saytı da bu serverdə qurulacaq. Onun `build` mərhələsi 1–2 GB yaddaş istəyir.

  Vultr planı serveri silmədən böyütməyə imkan verir (Change Plan). Kiçiltmək mümkün deyil.
- Xarici trafik: crawler gzip ilə saniyədə ən çox 1 sorğu göndərir. Ən pis halda bu, ayda təxminən 0.7 TB-dir, ona görə 3 TB limit kifayətdir.
- Saat qurşağı UTC-dir (servislərdə `TZ=UTC`). Gündəlik e-poçt hesabatı saat 09:00-dan sonra göndərilir: bu, UTC ilə 09:00, Bakı vaxtı ilə 13:00 deməkdir.

## 2. Quraşdırma

```bash
sudo apt update && sudo apt install -y python3 python3-venv git sqlite3
sudo adduser --system --group --home /opt/ecommerce-agent ecommerce
sudo -u ecommerce git clone <repo-url> /opt/ecommerce-agent
cd /opt/ecommerce-agent
sudo -u ecommerce python3 -m venv .venv
sudo -u ecommerce .venv/bin/pip install -r requirements.txt
```

4 GB RAM-lı serverdə 2 GB swap faylı yaradın. Swap gecəlik təmizləmə və Agent 1 eyni vaxta düşəndə prosesləri yaddaş çatışmazlığından qoruyur:

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo timedatectl set-timezone UTC
```

Playwright brauzerləri (`playwright install`) radar və Agent 1 üçün lazım deyil. Onları yalnız kreativ agentlər işlədir.

`requirements.txt` `google-genai>=2.3.0` tələb edir, ona görə təmiz quraşdırma 2.x versiyasını gətirir. Lokal mühitdə hələ 1.x qurulubsa, oranı da yeniləyin ki, iki mühit eyni davransın.

## 3. Açarlar (`.env`)

```bash
sudo -u ecommerce cp deploy/env.example .env
sudo -u ecommerce nano .env      # açarları yazın
sudo chmod 600 .env
```

`deploy/env.example` yalnız 1-ci agent və radar üçün lazım olan açarları göstərir. Digər agentlərin açarları layihənin `.env.example` faylındadır. `.env` faylını git-ə əlavə etməyin.

## 4. Datanın köçürülməsi

Radarın tarixçəsi və keşləri `data/` qovluğundadır. Köçürmədən əvvəl lokal paneli və radarı dayandırın, yoxsa SQLite faylları yarımçıq köçə bilər.

```bash
# lokal kompüterdən, layihə qovluğunda:
rsync -av data/ ecommerce@<vps>:/opt/ecommerce-agent/data/
rsync -av ecommerce.db ecommerce@<vps>:/opt/ecommerce-agent/
```

Windows-da `rsync` yoxdur. Arxivi Git Bash-də yaradıb `scp` ilə göndərin (`scp` Windows 10-un OpenSSH-ındadır):

```bash
tar czf data.tgz data ecommerce.db
scp data.tgz root@<vps>:/tmp/
ssh root@<vps> "cd /opt/ecommerce-agent && tar xzf /tmp/data.tgz && chown -R ecommerce:ecommerce data ecommerce.db && rm /tmp/data.tgz"
```

Ən vacib fayllar:
- `data/radar/radar_history.db`: müşahidələr, klasterlər, Trends və CJ keşi. `-wal` və `-shm` faylları varsa, onlar da köçürülməlidir;
- `data/radar/amazon/`, `data/radar/shopify/`: son skan snapshot-ları, sürət hesabı bunlarla müqayisə aparır;
- `data/radar/apify_usage.json`: Apify xərc jurnalı;
- `data/orders.db`: məhsul hovuzu və sifarişlər;
- `data/cj_token.json`: CJ tokeni. Köçürülməsə, worker yenisini alır.

Köçürmədən sonra radarı yalnız VPS-də işlədin. İki maşın eyni anda skan etsə, Shopify və Amazon limitləri iki dəfə tez dolur.

## 5. Servislər

```bash
sudo cp deploy/systemd/ecommerce-web.service deploy/systemd/ecommerce-radar.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ecommerce-web ecommerce-radar
```

Kataloq servisi bölmə 10-dakı ilk importdan sonra qoşulur.

Yoxlama:

```bash
systemctl status ecommerce-web ecommerce-radar
journalctl -u ecommerce-radar -f                 # radar logu
cat /opt/ecommerce-agent/data/radar/worker_health.json
```

`worker_health.json` son dövrü göstərir: hansı kateqoriya skan olundu, Shopify və Amazon nəticəsi, klaster sayı və xətalar.

Bir dövrü əl ilə işlətmək üçün əvvəl servisi dayandırın. Servis işləyirsə, kilid əl ilə işlədilən dövrü ötürür:

```bash
sudo systemctl stop ecommerce-radar
sudo -u ecommerce .venv/bin/python -m tools.radar_worker --once --category outdoor
sudo systemctl start ecommerce-radar
```

## 6. Veb panelə giriş

Panel yalnız `127.0.0.1:8000`-də dinləyir. Ona TLS ilə reverse proxy (Caddy və ya nginx) vasitəsilə daxil olun. Caddy nümunəsi:

```
panel.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Firewall:

```bash
sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
```

## 7. Amazon captcha və proxy

Datacenter IP-lərini Amazon tez-tez captcha ilə bloklayır. Worker ardıcıl 3 uğursuz Amazon skanından sonra Telegram-a xəbər göndərir (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`). Xəbər hər problem üçün bir dəfə gəlir: mənbə bərpa olunanda sayğac sıfırlanır.

Bloklama davam edərsə, `.env`-də `RADAR_HTTP_PROXY=http://user:password@host:port` yazın (ABŞ residential və ya ISP proxy) və radar servisini yenidən başladın. Proxy yalnız radarın Shopify və Amazon sorğularına tətbiq olunur. CJ, Apify və Gemini sorğuları birbaşa gedir.

## 8. Ehtiyat nüsxə

Gündəlik ehtiyat nüsxə üçün `crontab -e` (istifadəçi `ecommerce`):

```
30 3 * * * cd /opt/ecommerce-agent && sqlite3 data/radar/radar_history.db ".backup data/backup/radar_history.db" && tar czf data/backup/data-$(date +\%F).tgz --exclude=data/backup --exclude=data/catalog data ecommerce.db && find data/backup -name 'data-*.tgz' -mtime +14 -delete
45 3 * * 0 cd /opt/ecommerce-agent && sqlite3 data/catalog/catalog.db ".backup data/backup/catalog.db"
```

Kataloq böyükdür (1M məhsulda bir neçə GB), ona görə gündəlik arxivə daxil deyil. Ondan həftədə bir dəfə ayrıca nüsxə çıxarılır. Kataloq itərsə, radarın tarixçəsindən (`python -m tools.catalog.importer`) və worker-in yenidən oxuması ilə bərpa olunur.

Əvvəlcə `mkdir -p /opt/ecommerce-agent/data/backup` yaradın. Nüsxələri vaxtaşırı serverdən kənara da köçürün.

## 9. Yeniləmə

```bash
cd /opt/ecommerce-agent
sudo -u ecommerce git pull
sudo -u ecommerce .venv/bin/pip install -r requirements.txt
sudo systemctl restart ecommerce-web ecommerce-radar ecommerce-catalog
```

Radar dövrü yarımçıq qalsa, problem yaranmır: növbə `data/radar/scheduler_state.json`-da saxlanılır və worker ən çox gözləyən kateqoriyadan davam edir.

## 10. Məhsul kataloqu

Kataloq `data/catalog/catalog.db` faylındadır (SQLite, `tools/catalog/`). Ayrı fayl olduğu üçün toplu yazma radarı və Agent 1-i yavaşlatmır. Parametrlər `config/catalog_sources.json`-dadır. Amazon və TikTok Shop sətirləri yalnız daxili siqnaldır (`public = 0`).

Məhsullar üç yoldan gəlir:
- **Radarın öz skanları.** Shopify, Amazon və TikTok Shop skanları oxuduqlarını kataloqa da yazır, ona görə heç bir mağaza və siyahı iki dəfə oxunmur.
- **Mağaza tapma.** Tranco top-1M siyahısındakı domenlər DNS ilə yoxlanır: ünvanı Shopify şəbəkəsindədirsə, mağaza `new` kimi əlavə olunur. Saytın özünə sorğu getmir. Hər 24 saatda 50 min domen yoxlanır.
- **Crawler.** Növbəsi çatan mağazaların açıq `products.json`-unu oxuyur, mağazanın növünü (dropship, brand, unknown) təyin edir və dropship mağazalarda bestseller sırasını da götürür.
- **TikTok Shop (api.sh, `APISH_API_KEY`).**
  - Hər 6 saatda bir açar söz axtarışları aparılır. Açar sözlər `config/tiktok_shop_keywords.json`-dadır, bir axtarış təxminən 25 məhsul qaytarır.
  - Çox satan mağazaların ilk 20 məhsulu oxunur.
  - Aylıq sorğu limiti `tiktok.calls_per_month` parametridir və ayın günlərinə bölünür.
  - `sold` yığılan satış sayıdır, onun dəyişməsi satış sürətini verir.
- **Amazon (Keepa, `KEEPA_API_KEY`).**
  - Açar boşdursa, kollektor işləmir.
  - Hər növbədə yenilənmiş tokenlərlə Best Sellers siyahıları və onlardakı məhsulların detalları oxunur: satış reytinqi, aylıq satış, reytinq və rəy sayı.

İlk quraşdırma (radarın datası köçürüləndən sonra):

```bash
sudo -u ecommerce .venv/bin/python -m tools.catalog.importer      # radarın tarixçəsi kataloqa, bir dəfə
sudo -u ecommerce .venv/bin/python -m tools.catalog.stats         # saylar
sudo cp deploy/systemd/ecommerce-catalog.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now ecommerce-catalog
```

Yoxlama:

```bash
journalctl -u ecommerce-catalog -f
cat /opt/ecommerce-agent/data/catalog/worker_health.json
sudo -u ecommerce .venv/bin/python -m tools.catalog.stats         # mənbələr, kateqoriyalar, mağazalar, son işlər
```

Bir mənbə ardıcıl 3 dəfə uğursuz olsa, worker Telegram-a xəbər göndərir.

**Shopify limiti.** Shopify sorğu sayını bütün mağazalar üzrə IP-yə görə məhdudlaşdırır, radar da eyni IP-dən skan edir. Buna görə:
- crawler saniyədə təxminən bir sorğu göndərir;
- radar skan edərkən crawler gözləyir;
- ardıcıl 5 mağaza 429 qaytarsa, crawler həmin işi dayandırır.

Radarın Shopify skanları 429 almağa başlasa, `config/catalog_sources.json`-da `global_delay_s` dəyərini artırın (məsələn, 2.0).

Bir mənbəni əl ilə işlətmək üçün əvvəl servisi dayandırın, yoxsa kilid əl ilə işlədilən işi ötürür:

```bash
sudo systemctl stop ecommerce-catalog
sudo -u ecommerce .venv/bin/python -m tools.catalog.worker --once --source discovery --domains 20000
sudo -u ecommerce .venv/bin/python -m tools.catalog.worker --once --source shopify --stores 50
sudo -u ecommerce .venv/bin/python -m tools.catalog.shopify_crawler --domain example-store.com
sudo -u ecommerce .venv/bin/python -m tools.catalog.worker --once --source tiktok --calls 10
sudo -u ecommerce .venv/bin/python -m tools.catalog.worker --once --source keepa --calls 5
sudo systemctl start ecommerce-catalog
```

**Keepa-nı işə salmaq.**
1. Abunəlik alındıqdan sonra açarı `.env`-də `KEEPA_API_KEY=` sətrinə yazın.
2. `--once --source keepa --calls 5` ilə yoxlayın: cavabda `tokens_left` və `refill_rate` görünməlidir.
3. `sudo systemctl restart ecommerce-catalog` ilə servisi yenidən başladın.

**api.sh balansı.** Pulsuz plan ayda 1,000 kredit verir. $15-lıq birdəfəlik paket 7,500 kredit verir və onların vaxtı bitmir. Paket alındıqdan sonra `config/catalog_sources.json`-da:
- `tiktok.calls_per_month` dəyərini artırın (məsələn, 8000);
- `keyword_refresh_days` dəyərini 7-yə endirin.

## Qeydlər

- `web/` qovluğundakı Next.js paneli (SaaS) bu sənədə daxil deyil.
- Balın kalibrasiya hesabatı (göstərilən məhsullar, qərarlar və sifarişlər bal qruplarına görə): `sudo -u ecommerce .venv/bin/python -m tools.score_calibration`. Cədvəl `radar_history.db`-dədir, ona görə ehtiyat nüsxəyə daxildir.
- Lokal işləyəndə `.env`-də `BACKGROUND_JOBS` yazmayın (default `webapp`): onda radarı panel özü skan edir. Kod dəyişəndə avtomatik yenidən yükləmə lazımdırsa, `UVICORN_RELOAD=1` yazın.
