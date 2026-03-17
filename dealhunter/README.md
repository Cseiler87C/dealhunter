# ✈ DealHunter DMV

Daily flight deals from **Reagan (DCA)** and **Dulles (IAD)** airports.
Surfaces the top 5 "too cheap to be true" fares every morning — international,
domestic, and Scotland-priority routes. **All prices in USD.**

Live dashboard auto-refreshes via GitHub Actions + GitHub Pages. Zero hosting cost.

---

## What It Does

- Scans 40+ routes from DCA and IAD daily at 7 AM ET
- Compares live fares against 12-week USD median pricing via Amadeus API
- Flags deals **≥40% below median** on reputable airlines only
- Scotland watch: always flags IAD→EDI / IAD→GLA under **USD $550 RT**
- Filters to **30+ days out** only (your preference)
- Ranks top 5 by savings and writes to `data/deals.json`
- Dashboard learns your taste from Like/Skip interactions and re-ranks accordingly

---

## Deployment (One-Time Setup — ~45 minutes)

### Step 1: Get Your Amadeus API Key

1. Go to [developers.amadeus.com](https://developers.amadeus.com)
2. Create a free account → New App
3. Copy your **API Key** and **API Secret**
4. Free tier: 2,000 calls/day ✓

### Step 2: Fork / Clone This Repo

```bash
git clone https://github.com/YOURUSERNAME/dealhunter.git
cd dealhunter
```

### Step 3: Add GitHub Secrets

In your GitHub repo: **Settings → Secrets and variables → Actions → New repository secret**

| Secret Name | Value |
|---|---|
| `AMADEUS_API_KEY` | your key from Step 1 |
| `AMADEUS_API_SECRET` | your secret from Step 1 |

### Step 4: Enable GitHub Pages

**Settings → Pages → Source → Deploy from branch → `main` → `/ (root)` → Save**

Your dashboard will be live at:
`https://YOURUSERNAME.github.io/dealhunter`

### Step 5: Enable GitHub Actions

Go to the **Actions** tab → click **Enable Actions**. The workflow runs automatically at 7 AM ET daily.

To run it immediately: **Actions → Daily Flight Deal Scan → Run workflow**

---

## Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Copy and fill in credentials
cp .env.example .env

# Run a scan
python scripts/scraper.py

# Open dashboard
open index.html
```

---

## File Structure

```
dealhunter/
├── index.html                    # Dashboard (open in browser)
├── data/
│   └── deals.json                # Written by scraper daily
├── scripts/
│   └── scraper.py                # Amadeus API scanner
├── .github/
│   └── workflows/
│       └── daily-scan.yml        # GitHub Actions cron job
├── requirements.txt
├── .env.example
└── README.md
```

---

## Customization

Edit the top of `scripts/scraper.py`:

| Variable | Default | Description |
|---|---|---|
| `ORIGINS` | `["DCA","IAD"]` | Departure airports |
| `MIN_DAYS_OUT` | `30` | Minimum departure lead time |
| `MIN_DISCOUNT_PCT` | `40` | Minimum % below median |
| `SCOTLAND_MAX_USD` | `550` | Scotland special price trigger |
| `TOP_N_DEALS` | `5` | Deals returned per day |
| `APPROVED_AIRLINES` | *(see file)* | Whitelist of carrier IATA codes |

---

## Connecting Live Data to the Dashboard

The dashboard currently runs on demo data. Once your scraper is producing
`data/deals.json`, swap **one line** in `index.html`:

Find (near bottom of the script):
```js
// In production replace with: fetch('data/deals.json').then(r=>r.json()).then(init)
init(DEMO_DEALS);
```

Replace with:
```js
fetch('data/deals.json')
  .then(r => r.json())
  .then(payload => init(payload.deals))
  .catch(() => init(DEMO_DEALS));  // fallback to demo if fetch fails
```

---

## Currency

All prices throughout the app are in **USD**. The Amadeus API is called with
`currencyCode=USD`. No conversion is applied.

---

## License

MIT
