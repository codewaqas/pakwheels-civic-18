"""
PakWheels Civic Finder — Streamlit App
Hostable on Streamlit Cloud (no Selenium needed)
Run locally: streamlit run civic.py
"""

import time
import json
import random
from datetime import datetime

import requests
from bs4 import BeautifulSoup
import streamlit as st

# ── Page config ────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="🚗 Civic Finder",
    page_icon="🚗",
    layout="wide",
)

# ── Constants ──────────────────────────────────────────────────────────────────

CITY_CODES = {
    "Islamabad":    "ct_islamabad",
    "Rawalpindi":   "ct_rawalpindi",
    "Lahore":       "ct_lahore",
    "Karachi":      "ct_karachi",
    "Peshawar":     "ct_peshawar",
    "All Pakistan": None,
}

VARIANTS = {
    "oriel": "vr_oriel-1-8-i-vtec-cvt",
    "base":  "vr_1-8-i-vtec-cvt",
}

FIRST_OWNER_KEYWORDS = [
    "1st owner", "first owner", "1 owner", "one owner",
    "1st hand", "first hand", "ek malik", "1 malik",
    "1owner", "firstowner", "single owner", "only owner",
    "original owner", "one hand", "1 hand", "ist owner",
]

USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
]

# ── Helpers ────────────────────────────────────────────────────────────────────

def get_headers():
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Cache-Control": "max-age=0",
        "Referer": "https://www.pakwheels.com/used-cars/search/-/mk_honda/md_civic/",
    }


def build_url(city_code, year_start, year_end, variant_slug, page=1):
    parts = ["https://www.pakwheels.com/used-cars/search/-/mk_honda/md_civic"]
    if city_code:
        parts.append(city_code)
    parts.append(f"yr_{year_start}_{year_end}")
    parts.append(variant_slug)
    return "/".join(parts) + f"/?page={page}"


def parse_mileage(text):
    try:
        return int(text.lower().replace("km", "").replace(",", "").strip())
    except Exception:
        return 999_999


def parse_price(text):
    try:
        t = text.upper().replace("PKR", "").replace(",", "").strip()
        if "LAC" in t:
            t = t.replace("LACS", "").replace("LAC", "").strip()
            return int(float(t) * 100_000)
        return int(float(t))
    except Exception:
        return 0


def detect_first_owner(text):
    t = text.lower()
    return any(kw in t for kw in FIRST_OWNER_KEYWORDS)


def score_listing(l):
    price_score   = (l["price"] / 10_000_000) if l["price"] > 0 else 1.0
    mileage_score = (l["mileage_km"] / 200_000) if l["mileage_km"] < 999_999 else 1.0
    owner_bonus   = -0.05 if l.get("first_owner") else 0
    reg_bonus     = -0.1 if any(
        kw in (l.get("registered", "") + l.get("city", "")).lower()
        for kw in ["islamabad", "punjab", "rawalpindi", "lahore"]
    ) else 0
    return 0.4 * price_score + 0.4 * mileage_score + owner_bonus + reg_bonus


def passes_filter(l, max_price, max_km, year_filter, first_owner_only):
    if max_price and l["price"] > 0 and l["price"] > max_price:
        return False
    if max_km and l["mileage_km"] < 999_999:
        km_limit = int(max_km * 1.3) if l.get("first_owner") else max_km
        if l["mileage_km"] > km_limit:
            return False
    if year_filter and str(year_filter) not in l["year"]:
        return False
    if first_owner_only and not l.get("first_owner", False):
        return False
    return True

# ── Scraper ────────────────────────────────────────────────────────────────────

def scrape_page(url):
    """Fetch one search results page using requests."""
    listings = []
    try:
        session = requests.Session()
        # First hit the main search page to get cookies
        session.get(
            "https://www.pakwheels.com/used-cars/search/-/mk_honda/md_civic/",
            headers=get_headers(), timeout=15
        )
        resp = session.get(url, headers=get_headers(), timeout=15)
        resp.raise_for_status()
    except Exception as e:
        return listings, str(e)

    soup  = BeautifulSoup(resp.text, "html.parser")
    cards = soup.select("li.classified-listing")

    for card in cards:
        try:
            title_tag = card.select_one("a.car-name") or card.select_one("a.ad-detail-path")
            if not title_tag:
                continue
            title = title_tag.get_text(strip=True)
            href  = title_tag.get("href", "")
            link  = f"https://www.pakwheels.com{href}" if href.startswith("/") else href

            price_tag  = card.select_one("div.price-details")
            price_text = price_tag.get_text(strip=True) if price_tag else "N/A"
            price_int  = parse_price(price_text)

            row1 = [li.get_text(strip=True) for li in card.select("ul.search-vehicle-info li")]
            row2 = [li.get_text(strip=True) for li in card.select("ul.search-vehicle-info-2 li")]

            year         = row1[0] if len(row1) > 0 else "N/A"
            mileage      = row1[1] if len(row1) > 1 else "N/A"
            engine       = row1[2] if len(row1) > 2 else "N/A"
            fuel         = row2[0] if len(row2) > 0 else "N/A"
            transmission = row2[1] if len(row2) > 1 else "N/A"
            city         = row2[-1] if row2 else "N/A"
            mileage_int  = parse_mileage(mileage)

            # Clean city from JSON-LD
            jld = card.select_one("script[type='application/ld+json']")
            if jld:
                try:
                    data    = json.loads(jld.string)
                    url_str = data.get("offers", {}).get("url", "")
                    city    = url_str.split("in-")[-1].replace("-"," ").split("/")[0].title() or city
                except Exception:
                    pass

            reg_tag = card.select_one(".reg-no") or card.select_one("[class*='reg']")
            reg     = reg_tag.get_text(strip=True) if reg_tag else "N/A"

            updated_tag = card.select_one("div.pull-left.dated") or card.select_one(".dated")
            updated     = updated_tag.get_text(strip=True) if updated_tag else "N/A"

            listings.append({
                "title":        title,
                "year":         year,
                "price_text":   price_text,
                "price":        price_int,
                "mileage":      mileage,
                "mileage_km":   mileage_int,
                "engine":       engine,
                "fuel":         fuel,
                "transmission": transmission,
                "city":         city,
                "registered":   reg,
                "updated":      updated,
                "description":  "",
                "first_owner":  detect_first_owner(title),
                "url":          link,
            })
        except Exception:
            continue

    return listings, None

# ── Card renderer ──────────────────────────────────────────────────────────────

def render_card(i, l):
    variant_label = "🔵 Oriel" if l.get("variant") == "oriel" else "⚪ Base 1.8"
    owner_label   = "👤 1st Owner ✅" if l.get("first_owner") else "👤 Owner unknown"
    km_label      = f"{l['mileage_km']:,} km" if l["mileage_km"] != 999_999 else l["mileage"]

    with st.container(border=True):
        col1, col2, col3 = st.columns([3, 1, 1])
        with col1:
            st.markdown(f"### #{i} [{l['title']}]({l['url']})")
            st.caption(f"{variant_label}  ·  {owner_label}  ·  {l.get('updated','')}")
        with col2:
            st.metric("💰 Price", l["price_text"])
        with col3:
            st.metric("🛣 Mileage", km_label)

        c1, c2, c3 = st.columns(3)
        c1.caption(f"📍 **City:** {l['city']}")
        c2.caption(f"📋 **Reg:** {l['registered']}")
        c3.caption(f"🗓 **Year:** {l['year']}")

        st.link_button("🔗 View on PakWheels", l["url"])

# ── UI ─────────────────────────────────────────────────────────────────────────

st.title("🚗 PakWheels Civic 1.8 Finder")
st.caption("Honda Civic Oriel + Base 1.8  ·  2016–2017  ·  Results appear live")
st.divider()

with st.sidebar:
    st.header("🔧 Search Filters")

    cities = st.multiselect(
        "Cities",
        options=list(CITY_CODES.keys()),
        default=["Islamabad", "Rawalpindi"],
    )

    year_filter = st.selectbox(
        "Year",
        options=["Both (2016 & 2017)", "2016 only", "2017 only"],
    )
    year_int = None if "Both" in year_filter else int(year_filter[:4])

    st.divider()

    max_price_lac = st.slider("Max Price (lacs PKR)", 30, 90, 65)
    max_price     = max_price_lac * 100_000

    max_km = st.slider("Max Mileage (km)", 50_000, 200_000, 130_000, step=5_000)
    st.caption(f"ℹ️ 1st-owner: up to {int(max_km*1.3):,} km")

    st.divider()

    first_owner_only = st.toggle("1st Owner only", value=False)
    pages = st.slider("Pages per search", 1, 5, 2)
    est = len(cities or ["x","x"]) * 2 * pages * 12
    st.caption(f"~{est} listings to scan")

    st.divider()
    search_btn = st.button("🔍 Search Now", type="primary", use_container_width=True)

# ── Search ─────────────────────────────────────────────────────────────────────

if search_btn:
    if not cities:
        st.error("Please select at least one city.")
        st.stop()

    status     = st.empty()
    prog       = st.progress(0)
    st.divider()
    live_area  = st.container()

    all_results = []
    seen_urls   = set()
    city_codes  = [CITY_CODES[c] for c in cities]
    total_steps = len(city_codes) * len(VARIANTS) * pages
    step        = 0
    errors      = []

    for code in city_codes:
        city_label = [k for k,v in CITY_CODES.items() if v == code][0]

        for variant_name, variant_slug in VARIANTS.items():
            for page in range(1, pages + 1):
                step += 1
                pct   = step / total_steps
                label = f"🔍 {city_label} · {variant_name.upper()} · page {page}"
                prog.progress(pct, text=label)
                status.info(label)

                url              = build_url(code, 2016, 2017, variant_slug, page)
                results, err     = scrape_page(url)

                if err:
                    errors.append(f"Page {page} ({variant_name}): {err}")

                for r in results:
                    r["variant"] = variant_name

                if not results:
                    break

                new_count = 0
                for r in results:
                    if r["url"] in seen_urls:
                        continue
                    seen_urls.add(r["url"])
                    if passes_filter(r, max_price, max_km, year_int, first_owner_only):
                        all_results.append(r)
                        new_count += 1
                        with live_area:
                            render_card(len(all_results), r)

                time.sleep(0.5)  # polite delay

    prog.empty()

    if not all_results:
        if errors:
            status.error(f"No results. Errors: {errors[0]}")
            st.info("PakWheels may be blocking requests. Try again in a moment.")
        else:
            status.warning("No listings matched your filters. Try relaxing price or mileage.")
        st.stop()

    # Re-render in ranked order
    live_area.empty()
    ranked = sorted(all_results, key=score_listing)
    status.success(f"✅ Found **{len(ranked)}** listings")
    st.divider()

    for i, l in enumerate(ranked, 1):
        render_card(i, l)

    st.divider()
    st.download_button(
        "💾 Download as JSON",
        data=json.dumps(
            {"scraped_at": datetime.now().isoformat(), "count": len(ranked), "listings": ranked},
            indent=2, ensure_ascii=False,
        ),
        file_name="civic_listings.json",
        mime="application/json",
    )

else:
    st.markdown("""
    ### How to use
    1. Set your filters in the **sidebar**
    2. Click **🔍 Search Now**
    3. Results appear **live** as each page loads

    ### What it searches
    | | |
    |---|---|
    | 🔵 **Oriel 1.8** | Honda Civic Oriel 1.8 i-VTEC CVT |
    | ⚪ **Base 1.8** | Honda Civic 1.8 i-VTEC CVT |
    | 📅 **Years** | 2016 and 2017 |

    ### Speed tips
    - **2 pages** = ~30 seconds, ~50 listings
    - **5 pages** = ~90 seconds, ~120 listings
    - More cities = more time but more results
    """)
    st.info("👈 Set your filters and hit **Search Now**")
