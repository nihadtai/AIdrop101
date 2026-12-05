# VPS-də işə salma: veb panel və Trend Radar

Bu sənəd layihəni Linux VPS-də (Ubuntu 24.04 LTS) iki `systemd` servisi kimi işə salmağı izah edir:

| Servis | Fayl | Nə edir |
|---|---|---|
| `ecommerce-web` | `deploy/systemd/ecommerce-web.service` | Veb panel (FastAPI, `uvicorn`). Pipeline-ı, gündəlik hesabatı və təchizat monitorunu işlədir |
| `ecommerce-radar` | `deploy/systemd/ecommerce-radar.service` | Radar worker (`tools/radar_worker.py`). Hər saat bir kateqoriyanı skan edir və klasterləri yeniləyir |

Panel `BACKGROUND_JOBS=worker` ilə işləyir. Bu halda radarı yalnız worker skan edir. İki proses eyni vaxtda skan etmir, çünki ortaq `data/radar/radar_cycle.lock` kilidi var. Paneldəki "skan et" düyməsi də bu kilidi yoxlayır: skan gedirsə, 409 cavabı qaytarır.

## 1. Server

- **Region: ABŞ** (məsələn, us-east). Amazon qiymətləri çatdırılma ölkəsinə görə göstərir. Azərbaycan və ya Almaniya IP-sində qiymətlərin çoxu gizli qalır, ona görə marja hesablanmır.
- 2 vCPU və 2–4 GB RAM radar və panel üçün kifayətdir.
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
30 3 * * * cd /opt/ecommerce-agent && sqlite3 data/radar/radar_history.db ".backup data/backup/radar_history.db" && tar czf data/backup/data-$(date +\%F).tgz --exclude=data/backup data ecommerce.db && find data/backup -name 'data-*.tgz' -mtime +14 -delete
```

Əvvəlcə `mkdir -p /opt/ecommerce-agent/data/backup` yaradın. Nüsxələri vaxtaşırı serverdən kənara da köçürün.

## 9. Yeniləmə

```bash
cd /opt/ecommerce-agent
sudo -u ecommerce git pull
sudo -u ecommerce .venv/bin/pip install -r requirements.txt
sudo systemctl restart ecommerce-web ecommerce-radar
```

Radar dövrü yarımçıq qalsa, problem yaranmır: növbə `data/radar/scheduler_state.json`-da saxlanılır və worker ən çox gözləyən kateqoriyadan davam edir.

## Qeydlər

- `web/` qovluğundakı Next.js paneli (SaaS) bu sənədə daxil deyil.
- Balın kalibrasiya hesabatı (göstərilən məhsullar, qərarlar və sifarişlər bal qruplarına görə): `sudo -u ecommerce .venv/bin/python -m tools.score_calibration`. Cədvəl `radar_history.db`-dədir, ona görə ehtiyat nüsxəyə daxildir.
- Lokal işləyəndə `.env`-də `BACKGROUND_JOBS` yazmayın (default `webapp`): onda radarı panel özü skan edir. Kod dəyişəndə avtomatik yenidən yükləmə lazımdırsa, `UVICORN_RELOAD=1` yazın.
