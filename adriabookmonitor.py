import streamlit as st
import pandas as pd
from datetime import date, timedelta
from collections import defaultdict
import time
import requests
import io

st.set_page_config(
    page_title="Adria Ankaran – Competitor Price Monitor",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded",
)

SHEET_BASE = "https://docs.google.com/spreadsheets/d/e/2PACX-1vRbx6EnzVBv0ZlRvF6_GuO2ZlCUkrwFp9iR_GmViy5r41hzsexrBW84MdvXI-0DtNul4fEUaLGjx27C/pub"

SEGMENTS = {
    "Hotels": {
        "csv_url":     f"{SHEET_BASE}?gid=996668368&single=true&output=csv",
        "description": "Villas with balcony · Ankaran",
        # Vedno scrapamo vse tri zasedbe za ta objekt — brez opcije filtriranja.
        # Otroci so vedno stari do 10 let, v vseh scenarijih.
        "occupancies": [
            {"adults": 2, "ages": [],       "label": "2 odrasla"},
            {"adults": 2, "ages": [10],     "label": "2 odrasla + 1 otrok"},
            {"adults": 2, "ages": [10, 10], "label": "2 odrasla + 2 otroka"},
        ],
    },
    "Apartments": {
        "csv_url":     f"{SHEET_BASE}?gid=1575590147&single=true&output=csv",
        "description": "Adria Apartments · Ankaran",
        "occupancies": [
            {"adults": 4, "ages": [], "label": "4 odrasli"},
        ],
    },
}

FALLBACK_DATA = {
    "Hotels":      [],
    "Apartments":  [],
}

APIFY_ACTOR = "solidcode~booking-scraper"
APIFY_BASE  = "https://api.apify.com/v2"

st.html("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans:wght@300;400;500;700&display=swap');
html, body, [class*="css"] {
    font-family: 'Noto Sans', Helvetica Neue, Arial, sans-serif;
    color: #111;
}
.main { background: #f5f5f0; }
.hero-banner { background: #0058a3; padding: 1.5rem 2rem; color: white; margin-bottom: 2rem; border-radius: 2px; }
.hero-banner h1 { color: white; margin: 0 0 0.15rem 0; font-size: 1.5rem; font-weight: 700; }
.hero-banner p { margin: 0; opacity: 0.7; font-size: 0.85rem; }
.metric-card { background: white; padding: 1.4rem 1.6rem; border: 1px solid #e0e0e0; border-top: 3px solid #0058a3; border-radius: 2px; }
.metric-card h4 { margin: 0 0 0.3rem 0; font-size: 0.95rem; font-weight: 700; }
.metric-card p { margin: 0; font-size: 0.82rem; color: #555; }
.metric-card .n-comp { font-size: 0.8rem; color: #0058a3; font-weight: 600; margin-top: 0.5rem; }
.metric-card .adults-badge { display: inline-block; margin-top: 0.4rem; background: #f0f0f0; color: #333; font-size: 0.72rem; font-weight: 600; padding: 2px 8px; border-radius: 2px; }
.segment-header { padding: 0.3rem 0 0.7rem 0; margin-bottom: 0.8rem; border-bottom: 2px solid #111; }
.adults-pill { display: inline-block; background: #0058a3; color: white; font-size: 0.7rem; font-weight: 700; padding: 2px 9px; border-radius: 2px; letter-spacing: 0.05em; text-transform: uppercase; vertical-align: middle; margin-left: 0.5rem; }
[data-testid="metric-container"] { background: white; border: 1px solid #e0e0e0; border-radius: 2px; padding: 1rem 1.2rem; }
.stButton > button { background: #0058a3 !important; color: white !important; border: none !important; border-radius: 2px !important; font-weight: 700 !important; padding: 0.65rem 1.5rem !important; font-size: 0.88rem !important; width: 100% !important; letter-spacing: 0.05em !important; text-transform: uppercase !important; }
.stButton > button:hover { background: #004a8c !important; }
.stDownloadButton > button { background: white !important; color: #0058a3 !important; border: 2px solid #0058a3 !important; border-radius: 2px !important; font-weight: 700 !important; font-size: 0.8rem !important; }
.info-box { background: #fff9e0; border: 1px solid #ffd600; padding: 0.75rem 1rem; font-size: 0.8rem; color: #333; border-radius: 2px; }
.stTabs [data-baseweb="tab-list"] { gap: 0; border-bottom: 2px solid #111; }
.stTabs [data-baseweb="tab"] { border-radius: 0; font-weight: 600; font-size: 0.8rem; letter-spacing: 0.05em; text-transform: uppercase; padding: 0.5rem 1.2rem; color: #777; border: none; background: transparent; }
.stTabs [aria-selected="true"] { color: #111; border-bottom: 3px solid #0058a3; }
hr { border-color: #e0e0e0; }
</style>
""")


def fix_encoding(s):
    try:
        return s.encode("latin-1").decode("utf-8")
    except Exception:
        return s


def _get_apify_token():
    import os
    try:
        t = st.secrets["APIFY_TOKEN"]
        if t:
            return t
    except Exception:
        pass
    return os.getenv("APIFY_TOKEN")


@st.cache_data(ttl=300)
def load_sheet(seg_key):
    try:
        resp = requests.get(SEGMENTS[seg_key]["csv_url"], timeout=10)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text))
        df.columns = [c.strip().lower() for c in df.columns]
        return df
    except Exception:
        return pd.DataFrame(FALLBACK_DATA.get(seg_key, []))




def _run_apify(run_input, token, max_items=20):
    hdrs = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    r = requests.post(f"{APIFY_BASE}/acts/{APIFY_ACTOR}/runs", json=run_input, headers=hdrs, timeout=30)
    if not r.ok:
        # Pokaži pravi razlog (npr. actor ne obstaja / ni dostopa / napačen input) namesto tihega "ni podatkov".
        raise RuntimeError(f"Apify API {r.status_code}: {r.text[:300]}")
    data       = r.json()["data"]
    run_id     = data["id"]
    dataset_id = data["defaultDatasetId"]
    status = "RUNNING"
    for _ in range(60):
        time.sleep(5)
        status_data = requests.get(f"{APIFY_BASE}/actor-runs/{run_id}", headers=hdrs, timeout=15).json()["data"]
        status = status_data["status"]
        if status == "SUCCEEDED":
            break
        if status in ("FAILED", "ABORTED", "TIMED-OUT"):
            msg = status_data.get("statusMessage") or "(brez dodatnega sporočila)"
            raise RuntimeError(f"Apify run {status}: {msg} — preveri Apify konzolo, run_id={run_id}")
    else:
        raise RuntimeError(f"Apify run se ni zaključil v 5 minutah (zadnji status: {status}, run_id={run_id})")
    raw = requests.get(f"{APIFY_BASE}/datasets/{dataset_id}/items", headers=hdrs,
                       params={"format": "json", "clean": "true", "limit": max_items}, timeout=20).json()
    return raw if isinstance(raw, list) else []


def _match_url(h_url, urls):
    for u in urls:
        if "/hotel/" in u:
            slug = u.split("/hotel/")[1].split(".")[0]
            if slug and slug in h_url:
                return u
    return None


def _apify_single_run(urls, checkin, checkout, adults, ages, nights, token, destination="Ankaran, Slovenia"):
    """urls: seznam RAW hotelskih URL-jev iz Google Sheeta. 'search' je vrnjen nazaj, ker
    empirično brez njega actor vrne SAMO statične metapodatke (ime/zvezdice/naslov), price pa
    ostane null. Dodatni hoteli iz drugih krajev, ki bi jih 'search' morda vrnil, se NE prikažejo
    v tabeli — _match_url spodaj filtrira izključno na URL-je iz tvojega Google Sheeta."""
    out = {}
    run_input = {
        "search":     destination,
        "startUrls":  [u for u in urls if u.startswith("http")],
        "checkIn":    checkin.strftime("%Y-%m-%d"),
        "checkOut":   checkout.strftime("%Y-%m-%d"),
        "adults":     adults,
        "children":   len(ages),
        "rooms":      1,
        "currency":   "EUR",
        "language":   "en-gb",
        "sortBy":     "price_low",
        "includeRoomDetails": False,
        "maxResults": max(100, len(urls) * 2),
    }
    if ages:
        run_input["childrenAges"] = [str(a) for a in ages]  # actor pričakuje STRINGE, ne številk

    raw = _run_apify(run_input, token, max_items=len(urls) * 2)
    n_priced = 0
    for h in raw:
        if not isinstance(h, dict):
            continue
        h_url     = h.get("url") or h.get("bookingUrl") or ""
        price_obj = h.get("price") or {}
        price     = float(price_obj.get("amount") or 0) if isinstance(price_obj, dict) else 0.0
        per_night = float(price_obj.get("perNight") or 0) if isinstance(price_obj, dict) else 0.0
        if not per_night and price:
            per_night = round(price / nights, 2)
        stars     = int(h.get("stars") or 0)
        rating    = float(h.get("rating") or 0)
        meal_plan = h.get("breakfast") or "Brez zajtrka / ni podatka"

        if price <= 0:
            continue
        n_priced += 1
        matched = _match_url(h_url, urls)
        if not matched:
            continue
        if matched not in out:
            out[matched] = [{"price_eur": price, "per_night": per_night,
                             "stars": stars, "rating": rating,
                             "meal_plan": meal_plan, "source": "apify_live"}]

    if raw and n_priced == 0:
        st.warning(f"⚠️ Actor je vrnil {len(raw)} zapisov, a NOBEDEN ni imel cene "
                   f"(vsi 'price' = null). To ni napaka naše kode — actor sam ni pridobil cen "
                   f"za te datume/zasedbo. Preveri v Apify konzoli surov JSON izpis tega runa.")

    return out


def apify_fetch_all(urls_per_occ, checkin, checkout, token, progress_cb=None):
    """urls_per_occ: dict keyed by (adults, ages_tuple) -> list of RAW urls."""
    nights  = (checkout - checkin).days or 1
    results = {}
    items   = list(urls_per_occ.items())
    for i, ((adults, ages), raw_urls) in enumerate(items):
        if not raw_urls:
            results[(adults, ages)] = {}
            continue
        occ_label = f"{adults} odrasli" + (f" + otroci {list(ages)}" if ages else "")
        if progress_cb:
            progress_cb(i / len(items), f"Iskanje: {occ_label} · {len(raw_urls)} hotelov…")
        try:
            results[(adults, ages)] = _apify_single_run(raw_urls, checkin, checkout, adults, ages, nights, token)
        except Exception as e:
            st.warning(f"Napaka za {occ_label}: {e}")
            results[(adults, ages)] = {}
    return results


def assemble_segment(seg_key, sheet_df, checkin, checkout, occupancies, batch_by_occ):
    """occupancies: list of {"adults", "ages", "label"} dicts for this segment (ages = list of child ages).
    batch_by_occ: dict keyed by (adults, ages_tuple) -> {url: [variant, ...]}"""
    nights  = (checkout - checkin).days or 1
    results = []
    for occ in occupancies:
        adults, ages, label = occ["adults"], tuple(occ["ages"]), occ["label"]
        children = len(ages)
        batch = batch_by_occ.get((adults, ages), {})
        for _, row in sheet_df.iterrows():
            name     = fix_encoding(str(row.get("hotel", "")).strip())
            is_self  = str(row.get("type", "")).strip().lower() == "self"
            location = fix_encoding(str(row.get("location", "")).strip())
            url      = str(row.get("url", "")).strip()
            variants = batch.get(url, [])
            if variants:
                for v in variants:
                    results.append({"name": name, "location": location, "is_self": is_self,
                                    "adults": adults, "children": children, "occupancy": label,
                                    "nights": nights, "booking_url": url, "segment": seg_key, **v})
            else:
                results.append({"name": name, "location": location, "is_self": is_self,
                                "adults": adults, "children": children, "occupancy": label,
                                "nights": nights, "booking_url": url, "segment": seg_key,
                                "price_eur": None, "per_night": None,
                                "stars": 0, "rating": 0.0,
                                "meal_plan": "Ni razpoložljivosti", "source": "error"})
    return results


def render_table(df, key="default", seg_key=None):
    price_label = "Skupaj (BB) €" if seg_key == "Hotels" else \
                  "Skupaj (najem) €" if seg_key == "Apartments" else "Skupaj €"

    disp = df[["name", "location", "stars", "rating", "meal_plan",
               "adults", "children", "nights", "price_eur", "per_night", "is_self", "booking_url"]].copy()
    disp.columns = ["Hotel", "Kraj", "Zvezdice", "Ocena", "Vrsta ponudbe",
                    "Odrasli", "Otroci", "Noči", price_label, "Na noč €", "Naš hotel", "Link"]
    disp = disp.sort_values(["Hotel", price_label])
    disp["Zvezdice"]  = disp["Zvezdice"].apply(lambda n: "★" * int(n) if n else "–")
    disp["Naš hotel"] = disp["Naš hotel"].apply(lambda x: "✓" if x else "")
    st.dataframe(disp, use_container_width=True, hide_index=True,
                 column_config={
                     price_label: st.column_config.NumberColumn(format="€%.0f"),
                     "Na noč €": st.column_config.NumberColumn(format="€%.0f"),
                     "Ocena":    st.column_config.NumberColumn(format="%.1f"),
                     "Link":     st.column_config.LinkColumn("Booking.com"),
                 })

    # Gumbi: CSV, kopiranje, tiskanje
    csv = disp.to_csv(index=False).encode("utf-8")
    safe_key = key.replace(" ", "_").replace(".", "").replace("–", "_").replace("/", "_")

    # HTML tabela za kopiranje in tiskanje
    html_rows = ""
    for _, r in disp.iterrows():
        cena = f"€{r[price_label]:,.0f}" if pd.notna(r[price_label]) else "–"
        noc  = f"€{r['Na noč €']:,.0f}" if pd.notna(r['Na noč €']) else "–"
        nas  = "✓" if r['Naš hotel'] == "✓" else ""
        html_rows += f"""<tr>
            <td>{r['Hotel']}</td><td>{r['Kraj']}</td><td>{r['Zvezdice']}</td>
            <td>{r['Ocena']}</td><td>{r['Vrsta ponudbe']}</td>
            <td>{int(r['Odrasli'])}</td><td>{int(r['Otroci'])}</td><td>{int(r['Noči'])}</td>
            <td>{cena}</td><td>{noc}</td><td>{nas}</td>
        </tr>"""

    html_table = f"""<table border="1" cellpadding="4" cellspacing="0" style="border-collapse:collapse;font-family:Arial,sans-serif;font-size:12px;width:100%;">
        <thead style="background:#0058a3;color:white;">
            <tr><th>Hotel</th><th>Kraj</th><th>Zvezdice</th><th>Ocena</th><th>Vrsta ponudbe</th>
            <th>Odrasli</th><th>Otroci</th><th>Noči</th><th>{price_label}</th><th>Na noč €</th><th>Naš hotel</th></tr>
        </thead>
        <tbody>{html_rows}</tbody>
    </table>"""

    tab_copy, tab_print, tab_csv = st.columns(3)

    with tab_csv:
        st.download_button("↓ Prenesi CSV", csv, f"konkurenti_{safe_key}.csv", "text/csv", key=f"dl_{safe_key}")

    with tab_copy:
        copy_key = f"copy_{safe_key}"
        st.components.v1.html(f"""
        <button onclick="copyTable()" style="
            background:white;color:#0058a3;border:2px solid #0058a3;
            padding:6px 14px;font-weight:700;font-size:12px;cursor:pointer;
            letter-spacing:0.05em;text-transform:uppercase;width:100%;">
            ⎘ Kopiraj tabelo
        </button>
        <div id="tbl_{copy_key}" style="display:none">{html_table}</div>
        <script>
        function copyTable() {{
            var el = document.getElementById("tbl_{copy_key}");
            el.style.display = "block";
            var range = document.createRange();
            range.selectNode(el);
            window.getSelection().removeAllRanges();
            window.getSelection().addRange(range);
            document.execCommand("copy");
            window.getSelection().removeAllRanges();
            el.style.display = "none";
        }}
        </script>
        """, height=40)

    with tab_print:
        print_key = f"print_{safe_key}"
        st.components.v1.html(f"""
        <button onclick="printTable()" style="
            background:white;color:#0058a3;border:2px solid #0058a3;
            padding:6px 14px;font-weight:700;font-size:12px;cursor:pointer;
            letter-spacing:0.05em;text-transform:uppercase;width:100%;">
            ⎙ Natisni A4
        </button>
        <div id="ptbl_{print_key}" style="display:none">{html_table}</div>
        <script>
        function printTable() {{
            var tbl = document.getElementById("ptbl_{print_key}").innerHTML;
            var win = window.open("", "_blank");
            win.document.write("<html><head><title>Adria Ankaran – Cenik</title>");
            win.document.write("<style>body{{font-family:Arial,sans-serif;font-size:11px;margin:20px;}}");
            win.document.write("table{{border-collapse:collapse;width:100%;}}");
            win.document.write("th,td{{border:1px solid #ccc;padding:4px 6px;}}");
            win.document.write("thead{{background:#0058a3;color:white;}}");
            win.document.write("@page{{size:A4 landscape;margin:15mm;}}");
            win.document.write("</style></head><body>");
            win.document.write("<h3 style='color:#0058a3;margin-bottom:8px;'>Adria Ankaran — Monitor konkurentov</h3>");
            win.document.write(tbl);
            win.document.write("</body></html>");
            win.document.close();
            win.print();
        }}
        </script>
        """, height=40)


def render_occupancy_block(df, key, seg_key):
    """Renders the metric cards + table for a single occupancy slice of data."""
    df_p     = df[df["price_eur"].notna() & (df["price_eur"] > 0)].copy()
    self_avg = comp_avg = 0.0
    n_comp   = 0
    cheapest = priciest = None

    if not df_p.empty:
        best    = df_p.groupby(["name", "is_self"], as_index=False)["price_eur"].min()
        self_df = best[best["is_self"] == True]
        comp_df = best[best["is_self"] == False]
        if not self_df.empty:
            self_avg = float(self_df["price_eur"].mean())
        if not comp_df.empty:
            comp_avg = float(comp_df["price_eur"].mean())
            n_comp   = int(comp_df["name"].nunique())
            cheapest = comp_df.loc[comp_df["price_eur"].idxmin()]
            priciest = comp_df.loc[comp_df["price_eur"].idxmax()]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Naša povp. cena", f"€{self_avg:,.0f}" if self_avg else "–",
              delta=f"vs €{comp_avg:,.0f} trg" if comp_avg else None,
              delta_color="inverse" if self_avg > comp_avg else "normal")
    c2.metric("Konkurenti", n_comp)
    c3.metric("Najcenejši konkurent",
              f"€{float(cheapest['price_eur']):,.0f}" if cheapest is not None else "–",
              str(cheapest["name"]) if cheapest is not None else "")
    c4.metric("Najdražji konkurent",
              f"€{float(priciest['price_eur']):,.0f}" if priciest is not None else "–",
              str(priciest["name"]) if priciest is not None else "")

    st.divider()
    render_table(df, key=key, seg_key=seg_key)


def render_segment(df, seg_key, t_label):
    if df is None or df.empty:
        st.warning("Ni podatkov.")
        return
    if not {"name", "is_self", "price_eur", "occupancy"}.issubset(df.columns):
        st.warning("Napačni stolpci.")
        return

    occ_labels = list(dict.fromkeys(df["occupancy"]))  # ohrani vrstni red, brez podvajanja

    if len(occ_labels) <= 1:
        render_occupancy_block(df, key=f"{seg_key}_{t_label}", seg_key=seg_key)
        return

    # Objekt ima več zasedb (npr. Hotels: 2 odrasla / +1 otrok / +2 otroka) — vedno prikaži vse, brez filtra.
    occ_tabs = st.tabs(occ_labels)
    for occ_tab, label in zip(occ_tabs, occ_labels):
        with occ_tab:
            sub_df = df[df["occupancy"] == label]
            render_occupancy_block(sub_df, key=f"{seg_key}_{label}_{t_label}", seg_key=seg_key)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("### Nastavitve iskanja")
    st.divider()

    today = date.today()

    st.markdown("**Termin**")
    date_range = st.date_input(
        "Prihod → Odhod",
        value=(today, today + timedelta(days=1)),
        key="date_range"
    )
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        checkin, checkout = date_range[0], date_range[1]
        if checkout <= checkin:
            st.warning("Odhod mora biti po prihodu.")
            checkin  = today
            checkout = today + timedelta(days=1)
    else:
        checkin  = today
        checkout = today + timedelta(days=1)

    st.divider()
    st.markdown("**Objekt**")
    selected_segments = st.multiselect(
        "Prikaži objekte",
        options=list(SEGMENTS.keys()),
        default=[],
        placeholder="Izberi objekte…",
    )

    st.divider()
    search_btn = st.button("Poišči cene", use_container_width=True)

    st.html("""
<div class="info-box">
<b>Iskanje gostov:</b><br>
Hotels — vedno 3 zasedbe: 2 odrasla · 2 odrasla + 1 otrok · 2 odrasla + 2 otroka<br>
(otroci vedno do 10 let)<br>
Apartments — 4 odrasli
</div>
""")
    st.html("""
<div class="info-box" style="margin-top:0.5rem;">
<b>Podatki:</b> Seznam konkurentov se nalaga iz tvojega
<b>Google Sheeta</b>. Dodaj hotel v sheet — app se samodejno posodobi.
</div>
""")

# ── Hero ──────────────────────────────────────────────────────────────────────
st.html("""
<div class="hero-banner">
  <div style="display:flex;justify-content:space-between;align-items:center;">
    <div>
      <h1>Adria Ankaran — Monitor konkurentov</h1>
      <p>Slovenska obala · Primerjava cen · Booking.com</p>
    </div>
    <img src="https://www.adria-ankaran.si//app/uploads/2025/10/logo-Adria.jpg"
         style="height:105px;width:105px;object-fit:contain;flex-shrink:0;margin-left:2rem;">
  </div>
</div>
""")

# ── Welcome ───────────────────────────────────────────────────────────────────
if not search_btn:
    n_cols    = min(3, len(SEGMENTS))
    seg_items = list(SEGMENTS.items())
    for chunk_start in range(0, len(seg_items), n_cols):
        chunk = seg_items[chunk_start:chunk_start + n_cols]
        cols  = st.columns(len(chunk))
        for col, (seg_key, seg) in zip(cols, chunk):
            sheet_df = load_sheet(seg_key)
            n_comp   = len(sheet_df[sheet_df["type"] == "competitor"]) if "type" in sheet_df.columns else "?"
            badges   = "".join(f'<span class="adults-badge">{o["label"]}</span> '
                               for o in seg["occupancies"])
            with col:
                st.html(f"""<div class="metric-card">
                    <h4>{seg_key}</h4>
                    <p>{seg['description']}</p>
                    <p class="n-comp">{n_comp} konkurentov</p>
                    {badges}
                </div>""")
        st.write("")
    st.info("Vnesi termin, izberi objekte, nato klikni **Poišči cene**.")
    st.stop()

# ── Validacija ────────────────────────────────────────────────────────────────
if not selected_segments:
    st.warning("Izberi vsaj en objekt.")
    st.stop()

t_label = f"{checkin.strftime('%d.%m.%y')}–{checkout.strftime('%d.%m.%y')}"

# ── Token ─────────────────────────────────────────────────────────────────────
token = _get_apify_token()
if not token:
    st.error("Manjka APIFY_TOKEN v Streamlit Secrets.")
    st.stop()

# ── Fetch ─────────────────────────────────────────────────────────────────────
prog = st.progress(0, text="Nalagam seznam hotelov…")

sheets_data = {}
for seg_key in selected_segments:
    sheets_data[seg_key] = load_sheet(seg_key)

urls_per_occ = defaultdict(list)
for seg_key in selected_segments:
    for occ in SEGMENTS[seg_key]["occupancies"]:
        occ_key = (occ["adults"], tuple(occ["ages"]))
        for _, row in sheets_data[seg_key].iterrows():
            u = str(row.get("url", "")).strip()
            if u.startswith("http") and u not in urls_per_occ[occ_key]:
                urls_per_occ[occ_key].append(u)

total_hotels = sum(len(v) for v in urls_per_occ.values())
st.caption(f"{total_hotels} iskanj hotelov (vse zasedbe skupaj) · {t_label}")

def _progress_cb(pct, msg):
    prog.progress(min(pct * 0.85, 0.85), text=msg)

batch = apify_fetch_all(dict(urls_per_occ), checkin, checkout, token, _progress_cb)

prog.progress(0.9, text="Sestavljam rezultate…")
all_data = {}
for seg_key in selected_segments:
    occupancies  = SEGMENTS[seg_key]["occupancies"]
    batch_by_occ = {(o["adults"], tuple(o["ages"])): batch.get((o["adults"], tuple(o["ages"])), {})
                    for o in occupancies}
    rows = assemble_segment(seg_key, sheets_data[seg_key], checkin, checkout,
                            occupancies, batch_by_occ)
    df     = pd.DataFrame(rows)
    df["termin"] = t_label
    all_data[seg_key] = df

prog.progress(1.0, text="Končano.")
time.sleep(0.3)
prog.empty()

st.caption(f"Živi podatki · Booking.com · {t_label}")

# ── Tabs ──────────────────────────────────────────────────────────────────────
seg_tabs = st.tabs(selected_segments)
for tab, seg_key in zip(seg_tabs, selected_segments):
    seg          = SEGMENTS[seg_key]
    occ_pills    = "".join(f'<span class="adults-pill">{o["label"]}</span>' for o in seg["occupancies"])
    with tab:
        st.html(f"""
<div class="segment-header">
  <b style="font-size:1.05rem;">{seg_key}</b>
  {occ_pills}
  &nbsp;&nbsp;<span style="font-size:0.8rem;color:#666;">{seg['description']}</span>
</div>""")
        render_segment(all_data[seg_key], seg_key, t_label)

