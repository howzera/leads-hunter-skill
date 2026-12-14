# Deterministic 0-100 Lead Scoring & Website Platform Fingerprinting

## Why Deterministic Scoring Matters

LLMs are great at semantic classification (triage), but poor at consistent arithmetic across hundreds of leads. Leads Hunter separates:
- **`fit` (0–100, LLM)**: *Does this type of business fit our ICP and services?*
- **`score` (0–100, Deterministic Code)**: *How severe is their verifiable digital gap, and do they have proven demand/ability to pay?*

Final ranking orders by **`fit DESC, score DESC`**.

---

## Signal Matrix (`engine/scoring.py`)

Total score is `min(100, sum(signal_points))`. Closed businesses immediately receive `0` (`["closed"]`).

| Signal Code | Points | Category | Condition |
|---|---:|---|---|
| `no_website` | **+45** | Digital Gap | Verified business has no website URL (Google Details or manual verification) |
| `social_only` | **+40** | Digital Gap | Website URL (or its redirect target) points only to Instagram, Facebook, Linktree, TikTok, WhatsApp, Beacons, or Google Sites |
| `site_down` | **+40** | Digital Gap | Website times out, fails DNS/TLS, or returns HTTP `>= 400` |
| `no_https` | **+15** | Tech Debt | Live website resolves over plain `http://` |
| `no_viewport` | **+15** | Tech Debt | Live HTML lacks `<meta name="viewport" ...>` |
| `very_slow` | **+20** | Tech Debt | Mobile PageSpeed Insights performance `< 30` |
| `slow` | **+10** | Tech Debt | Mobile PageSpeed Insights performance `30–49` |
| `instagram` | **+15** | Hot Signal | Passive Instagram presence detected via OSM tag, social-only URL, or homepage link |
| `strong_reviews` | **+25** | Proof / Budget | Google rating `>= 4.3` AND review count `>= 100` |
| `good_reviews` | **+15** | Proof / Budget | Google rating `>= 4.0` AND review count `>= 30` |
| `no_booking` | **+15** | Conversion Gap | Vertical is booking/reservation-dependent AND neither Google `reservable` nor a detected booking platform exists |
| `website_unverified` | **0** | Safeguard | OSM entry has no website tag and has not been verified via Google or web lookup |
| `closed` | **0** | Disqualifier | `CLOSED_PERMANENTLY` or `CLOSED_TEMPORARILY` (overrides total to `0`) |

### Highest-Converting Lead Patterns
1. **No Website + Active Instagram (`+45 + +15` + Reviews `+15/+25` + No Booking `+15` = 90–100)**:
   The owner already cares about marketing and attracts eyeballs on social media, but leaks leads because searchers and profile visitors have no fast landing page or direct booking/capture flow.
2. **Strong Reviews + Broken / Slow Site + No Booking (`+40 + +25 + +15` = 80)**:
   Proven healthy revenue and customer demand, actively losing high-intent local Google searches.
3. **Optional Meta Business Discovery Upgrade**:
   If you operate an official Meta Business App, you can optionally query Instagram Business Discovery (official Graph API — never logged-in scraping) to prioritize accounts posting `< 7 days` ago or `>= 8 posts/month`.

---

## Safe Website Inspection (`engine/scoring.py` + `engine/platforms.py`)

When auditing a prospect's website, `check_site()` performs a single passive HTTP GET:
- **SSRF protection**: accepts only `http://` and `https://`; resolves DNS and blocks `localhost`, `.local`, private RFC1918 ranges, loopback, link-local, multicast, and cloud metadata IPs (`169.254.169.254`), including across HTTP redirects.
- **Resource bounds**: `10s` timeout, max `400 KB` HTML read, zero JavaScript execution.
- **Social-only redirect catch**: if `https://business.example` redirects straight to `https://instagram.com/...`, it is accurately classified as `social_only`.

### Detected Technology Fingerprints
- **Booking / Appointments**: Booksy, Fresha, Treatwell, Calendly, Cal.com, Doctoralia, Setmore, SimplyBook, Reservio, Timify, Bookitit, Koibox, Salonized, Flowww, Mindbody, Vagaro, Zenoti, Square Appointments, Trinks, AppBarber.
- **Hospitality Reservations**: TheFork, ElTenedor, OpenTable, Resy, CoverManager, Restoo, DISH, Booking.com, Airbnb.
- **Delivery**: Uber Eats, DoorDash, Glovo, Just Eat, iFood, Rappi.
- **E-commerce**: Shopify, WooCommerce, Nuvemshop / Tiendanube.
- **CMS / Builders**: WordPress (`wp-content`), Wix, Squarespace, Webflow.
- **Payments / Reviews / Ops**: Stripe, SumUp, Mercado Pago, Holded, Tripadvisor.
- **Passive Contact Signals**: social profile URLs (`instagram`, `facebook`, `tiktok`, `linkedin`, `youtube`, `x`), WhatsApp links (`wa.me`, `api.whatsapp.com`), and public business emails (excluding image asset filenames).
