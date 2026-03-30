"""
PakWheels Civic Finder — Streamlit App (Fast Edition)
Run with: streamlit run civic.py

Optimisations:
  - Pages default reduced to 2 per city/variant
  - Wait times cut in half
  - Descriptions OFF by default
  - Results stream live as each page is scraped
"""

import time
import json
from datetime import datetime

import streamlit as st
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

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

# ── Driver ─────────────────────────────────────────────────────────────────────

def make_driver():
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1400,900")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    opts.add_argument(
        "user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
    service = Service(ChromeDriverManager().install())
    driver  = webdriver.Chrome(service=service, options=opts)
    driver.execute_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )
    return driver

# ── Helpers ────────────────────────────────────────────────────────────────────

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

# ── Page scraper ───────────────────────────────────────────────────────────────

def scrape_search_page(driver, url):
    listings = []
    try:
        driver.get(url)
        # ⚡ Reduced timeout: 10s instead of 15s
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "li.classified-listing"))
        )
        time.sleep(0.8)  # ⚡ Was 1.5s
    except Exception:
        return listings

    soup  = BeautifulSoup(driver.page_source, "html.parser")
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

            jld = card.select_one("script[type='application/ld+json']")
            if jld:
                try:
                    data     = json.loads(jld.string)
                    url_str  = data.get("offers", {}).get("url", "")
                    city     = url_str.split("in-")[-1].replace("-", " ").split("/")[0].title() or city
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

    return listings


def fetch_listing_detail(driver, url):
    try:
        driver.get(url)
        WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "body"))
        )
        time.sleep(1.5)  # ⚡ Was 2s
        soup = BeautifulSoup(driver.page_source, "html.parser")
        desc = ""
        for h2 in soup.select("h2.ad-detail-heading"):
            if "seller" in h2.get_text(strip=True).lower() or "comment" in h2.get_text(strip=True).lower():
                for sib in h2.next_siblings:
                    if hasattr(sib, "get_text"):
                        text = sib.get_text(separator=" ", strip=True)
                        if len(text) > 20:
                            desc = text[:600] + ("…" if len(text) > 600 else "")
                            break
                if desc:
                    break
        if not desc:
            for tag in soup.select("[class*='detail'] p"):
                text = tag.get_text(separator=" ", strip=True)
                if len(text) > 30:
                    desc = text[:600] + ("…" if len(text) > 600 else "")
                    break
        return desc or "No description found.", detect_first_owner(desc)
    except Exception as e:
        return f"Error: {e}", False

# ── Result card renderer ───────────────────────────────────────────────────────

def render_card(i, l):
    variant_label = "🔵 Oriel" if l.get("variant") == "oriel" else "⚪ Base 1.8"
    owner_label   = "👤 1st Owner ✅" if l.get("first_owner") else "👤 Owner unknown"
    km_label      = f"{l['mileage_km']:,} km" if l["mileage_km"] != 999_999 else l["mileage"]

    with st.container(border=True):
        col1, col2, col3 = st.columns([3, 1, 1])
        with col1:
            st.markdown(f"### #{i} [{l['title']}]({l['url']})")
            st.caption(f"{variant_label}  ·  {owner_label}  ·  {l.get('updated', '')}")
        with col2:
            st.metric("💰 Price", l["price_text"])
        with col3:
            st.metric("🛣 Mileage", km_label)

        col4, col5, col6 = st.columns(3)
        with col4:
            st.caption(f"📍 **City:** {l['city']}")
        with col5:
            st.caption(f"📋 **Reg:** {l['registered']}")
        with col6:
            st.caption(f"🗓 **Year:** {l['year']}")

        desc = l.get("description", "").strip()
        if desc:
            with st.expander("📝 Seller Description"):
                st.write(desc)

        st.link_button("🔗 View on PakWheels", l["url"])

# ── UI ─────────────────────────────────────────────────────────────────────────

st.title("🚗 PakWheels Civic 1.8 Finder")
st.caption("Oriel + Base 1.8  ·  2016–2017  ·  Results appear live as pages load")
st.divider()

# ── Sidebar ────────────────────────────────────────────────────────────────────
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
        index=0,
    )
    year_int = None if "Both" in year_filter else int(year_filter[:4])

    st.divider()

    max_price = st.slider(
        "Max Price (PKR lacs)",
        min_value=30, max_value=90, value=65, step=1,
    ) * 100_000

    max_km = st.slider(
        "Max Mileage (km)",
        min_value=50_000, max_value=200_000, value=130_000, step=5_000,
    )
    st.caption(f"ℹ️ 1st-owner cars: up to {int(max_km * 1.3):,} km")

    st.divider()

    first_owner_only = st.toggle("1st Owner only", value=False)

    # ⚡ Descriptions OFF by default
    fetch_desc = st.toggle("Fetch full descriptions (slower)", value=False)

    # ⚡ Default pages reduced to 2
    pages = st.slider("Pages per city/variant", min_value=1, max_value=6, value=2)
    st.caption(f"~{len(cities or ['x','x']) * 2 * pages * 12} listings max")

    st.divider()
    search_btn = st.button("🔍 Search Now", type="primary", use_container_width=True)

# ── Search ─────────────────────────────────────────────────────────────────────

if search_btn:
    if not cities:
        st.error("Please select at least one city.")
        st.stop()

    status     = st.empty()
    prog       = st.progress(0)
    results_hd = st.empty()
    st.divider()

    # Live results container
    live_area  = st.container()

    status.info("🌐 Starting Chrome…")

    driver      = make_driver()
    all_results = []
    seen_urls   = set()
    city_codes  = [CITY_CODES[c] for c in cities]
    total_steps = len(city_codes) * len(VARIANTS) * pages
    step        = 0

    try:
        # ── Scrape pages — show results live ──────────────────────────────
        for code in city_codes:
            city_label = [k for k, v in CITY_CODES.items() if v == code][0]

            for variant_name, variant_slug in VARIANTS.items():
                for page in range(1, pages + 1):
                    step += 1
                    prog.progress(step / total_steps,
                                  text=f"🔍 {city_label} · {variant_name.upper()} · page {page}")

                    url     = build_url(code, 2016, 2017, variant_slug, page)
                    results = scrape_search_page(driver, url)

                    for r in results:
                        r["variant"] = variant_name

                    if not results:
                        break

                    # Filter and deduplicate
                    for r in results:
                        if r["url"] in seen_urls:
                            continue
                        seen_urls.add(r["url"])
                        if passes_filter(r, max_price, max_km, year_int, first_owner_only):
                            all_results.append(r)
                            # ⚡ Show card immediately as it arrives
                            with live_area:
                                render_card(len(all_results), r)

        # ── Optionally enrich descriptions ────────────────────────────────
        if fetch_desc and all_results:
            targets = sorted(all_results, key=score_listing)[:20]
            for i, l in enumerate(targets):
                prog.progress(1.0, text=f"📄 Reading description {i+1}/{len(targets)}…")
                desc, is_first = fetch_listing_detail(driver, l["url"])
                l["description"] = desc
                if is_first:
                    l["first_owner"] = True

    finally:
        driver.quit()

    prog.empty()

    if not all_results:
        status.warning("No listings matched. Try relaxing price, mileage, or city.")
        st.stop()

    # Re-sort and re-render all in ranked order
    live_area.empty()
    ranked = sorted(all_results, key=score_listing)

    status.success(f"✅ Done — **{len(ranked)}** listings found")
    st.divider()

    for i, l in enumerate(ranked, 1):
        render_card(i, l)

    # ── Download ──────────────────────────────────────────────────────────
    st.divider()
    st.download_button(
        label="💾 Download as JSON",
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
    1. Set your filters in the **sidebar** on the left
    2. Click **🔍 Search Now**
    3. Results appear **live** as each page loads — no waiting till the end

    ### What it searches
    | | |
    |---|---|
    | 🔵 **Oriel 1.8** | Honda Civic Oriel 1.8 i-VTEC CVT |
    | ⚪ **Base 1.8** | Honda Civic 1.8 i-VTEC CVT |
    | 📅 **Years** | 2016 and 2017 |

    ### Speed tips
    - Keep **pages = 2** for fastest results (~30 sec)
    - Add cities only if you need them — each city doubles the time
    - Turn on **Fetch descriptions** only when you want 1st-owner detection
    """)
    st.info("👈 Set filters in the sidebar and hit **Search Now**")
