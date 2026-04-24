import streamlit as st
import pandas as pd
import os
import glob
from datetime import date
from concurrent.futures import ThreadPoolExecutor, as_completed
import warnings
warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────────
#  PAGE CONFIG
# ─────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Netwise Position Viewer",
    page_icon="📊",
    layout="wide",
)

st.markdown("""
<style>
    .block-container { padding-top: 1.2rem !important; }

    .main-header {
        font-size: 24px; font-weight: 800; color: #0d47a1;
        border-bottom: 3px solid #0d47a1;
        padding-bottom: 6px; margin-bottom: 18px;
        letter-spacing: 0.5px;
    }

    .card-row { display: flex; gap: 14px; flex-wrap: wrap; margin-bottom: 18px; }
    .card {
        flex: 1; min-width: 150px;
        border-radius: 10px; padding: 14px 18px;
        box-shadow: 0 2px 6px rgba(0,0,0,0.08);
    }
    .card-label { font-size: 11px; font-weight: 700; text-transform: uppercase;
                  letter-spacing: 0.8px; color: #666; margin-bottom: 4px; }
    .card-value { font-size: 26px; font-weight: 800; margin: 0; }

    .c-buy   { background:#e8f5e9; border-left: 5px solid #2e7d32; }
    .c-sell  { background:#ffebee; border-left: 5px solid #c62828; }
    .c-net   { background:#e3f2fd; border-left: 5px solid #1565c0; }
    .c-pnl   { background:#fff8e1; border-left: 5px solid #f57f17; }
    .c-bamt  { background:#f3e5f5; border-left: 5px solid #6a1b9a; }
    .c-samt  { background:#fce4ec; border-left: 5px solid #ad1457; }
    .c-date  { background:#e0f7fa; border-left: 5px solid #006064; }
    .c-files { background:#f1f8e9; border-left: 5px solid #558b2f; }

    .c-buy  .card-value { color: #2e7d32; }
    .c-sell .card-value { color: #c62828; }
    .c-net  .card-value { color: #1565c0; }
    .c-files .card-value { color: #558b2f; }

    .sec-head {
        font-size: 15px; font-weight: 700; color: #333;
        border-left: 4px solid #0d47a1; padding-left: 10px;
        margin: 18px 0 10px 0;
    }
    .cache-badge {
        display:inline-block; background:#e8f5e9; color:#2e7d32;
        border-radius:6px; padding:2px 10px; font-size:12px;
        font-weight:700; margin-left:10px; border:1px solid #a5d6a7;
    }
    .csv-badge {
        display:inline-block; background:#fff8e1; color:#f57f17;
        border-radius:6px; padding:2px 10px; font-size:12px;
        font-weight:700; margin-left:10px; border:1px solid #ffe082;
    }
    hr { border: none; border-top: 1px solid #e0e0e0; margin: 14px 0; }
</style>
""", unsafe_allow_html=True)

st.markdown(
    '<div class="main-header">📊 Netwise Position Viewer &nbsp;|&nbsp; Client Search</div>',
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────
#  EXACT COLUMN MAP  (your actual schema)
# ─────────────────────────────────────────────────────────────
COL = {
    "client":       "AccountID",
    "symbol":       "TradingSymbol",
    "segment":      "ExchangeSegment",
    "product":      "ProductType",
    "lot":          "Marketlot",
    "buy_qty":      "OpenBuyQuantity",
    "sell_qty":     "OpenSellQuantity",
    "net_qty":      "Quantity",
    "buy_avg":      "BuyAveragePrice",
    "sell_avg":     "SellAveragePrice",
    "buy_amt":      "BuyAmount",
    "sell_amt":     "SellAmount",
    "net_amt":      "NetAmount",
    "unrealized":   "UnrealizedMTM",
    "realized":     "RealizedMTM",
    "mtm":          "MTM",
    "bep":          "BEP",
    "sym_clean":    "SYMBOL",
    "instr":        "INSTRUMENT NAME",
    "strike":       "STRIKE",
    "opt_type":     "OPTION TYPE",
    "day_or_net":   "DayOrNet",
}

NEEDED_COLS = list(COL.values())

# ─────────────────────────────────────────────────────────────
#  SIDEBAR
# ─────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️  Settings")

    base_path = st.text_input(
        "Base Directory",
        value=r"Z:\API_data_backup\data\netwise\ALL",
    )

    st.divider()

    # ── Date Mode toggle ──────────────────────────────────────
    search_mode = st.radio(
        "📅 Date Mode",
        ["Single Date", "All Dates"],
        horizontal=True,
        help="Single Date: load one day's data. All Dates: scan every date folder for the client.",
    )

    if search_mode == "Single Date":
        sel_date = st.date_input("📅 Date", value=date.today())
        date_str = sel_date.strftime("%Y%m%d")
        folder   = os.path.join(base_path, date_str)
        st.markdown(f"**Folder:** `{folder}`")
    else:
        sel_date = date.today()          # placeholder — not used in all-dates mode
        date_str = sel_date.strftime("%Y%m%d")
        folder   = os.path.join(base_path, date_str)
        st.info("📂 All YYYYMMDD sub-folders under Base Directory will be scanned.")

    st.divider()

    filter_net = st.checkbox(
        "Show only NET rows", value=True,
        help="Filters DayOrNet == 'net'"
    )

    SEGMENT_OPTIONS = ["ALL", "NSECM", "NSEFO", "BSECM", "BSEFO", "NSECD", "NSE", "BSE"]
    filter_seg = st.selectbox(
        "Segment Filter",
        SEGMENT_OPTIONS,
        index=0,
    )

    st.divider()

    # ── Parquet cache controls ────────────────────────────────
    st.subheader("⚡ Parquet Cache")
    cache_dir = st.text_input(
        "Cache Directory",
        value=r"Z:\API_data_backup\data\netwise\_parquet_cache",
        help="Parquet files will be saved here for fast re-loads."
    )

    force_rebuild = st.button(
        "🔄 Force Rebuild Cache",
        help="Re-read all CSVs and overwrite parquet cache for selected date.",
        use_container_width=True,
    )

    st.divider()
    st.subheader("📂 Upload CSV (fallback)")
    uploaded = st.file_uploader("Upload netwise CSV", type=["csv", "CSV"])


# ─────────────────────────────────────────────────────────────
#  HELPERS
# ─────────────────────────────────────────────────────────────

def _try_read_csv(path: str) -> pd.DataFrame:
    """Read a single CSV with fallback encodings. Returns empty DF on failure."""
    for enc in ["utf-8", "latin-1", "cp1252"]:
        try:
            df = pd.read_csv(path, encoding=enc, low_memory=False, dtype=str)
            df.columns = df.columns.str.strip()
            keep = [c for c in df.columns if c in NEEDED_COLS]
            if keep:
                df = df[keep]
            return df
        except UnicodeDecodeError:
            continue
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


def _parallel_read_csvs(file_list: list, max_workers: int = 10) -> list:
    """Read multiple CSV files in parallel using threads."""
    results = {}
    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        future_map = {ex.submit(_try_read_csv, f): f for f in file_list}
        for future in as_completed(future_map):
            df = future.result()
            if not df.empty:
                results[future_map[future]] = df
    return [results[f] for f in file_list if f in results]


def _parquet_path(cache_dir: str, date_str: str) -> str:
    """Return the parquet file path for a given date."""
    os.makedirs(cache_dir, exist_ok=True)
    return os.path.join(cache_dir, f"netwise_{date_str}.parquet")


def _build_parquet_from_folder(folder: str, cache_dir: str, date_str: str) -> pd.DataFrame:
    """
    Read all netwise CSVs from folder in parallel,
    concatenate, cast numeric cols, and save as parquet.
    Returns the combined DataFrame.
    """
    files  = glob.glob(os.path.join(folder, "netwise_*.CSV"))
    files += glob.glob(os.path.join(folder, "netwise_*.csv"))
    files  = list(set(files))

    if not files:
        return pd.DataFrame()

    frames = _parallel_read_csvs(files)
    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)

    # Cast numeric columns for faster downstream ops & smaller parquet size
    NUM_KEYS = [
        "buy_qty", "sell_qty", "net_qty",
        "buy_avg", "sell_avg",
        "buy_amt", "sell_amt", "net_amt",
        "unrealized", "realized", "mtm", "bep", "lot", "strike",
    ]
    for k in NUM_KEYS:
        c = COL.get(k)
        if c and c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")

    # Strip whitespace on string cols
    for c in df.select_dtypes("object").columns:
        df[c] = df[c].str.strip()

    pq_path = _parquet_path(cache_dir, date_str)
    try:
        df.to_parquet(pq_path, index=False, engine="pyarrow", compression="snappy")
    except Exception as e:
        st.warning(f"⚠️ Could not save parquet cache: {e}")

    return df


@st.cache_data(ttl=300, show_spinner=False)
def load_folder_data(folder: str, cache_dir: str, date_str: str, _force: bool = False) -> tuple:
    """
    Master loader. Returns (df, source_label) where source_label is 'parquet' or 'csv'.
    Uses parquet cache if available; otherwise builds from CSVs and saves cache.
    _force=True forces CSV rebuild even if parquet exists.
    """
    pq_path = _parquet_path(cache_dir, date_str)

    # ── Try parquet first ──────────────────────────────────────
    if not _force and os.path.isfile(pq_path):
        try:
            df = pd.read_parquet(pq_path, engine="pyarrow")
            return df, "parquet"
        except Exception:
            pass  # Corrupt parquet → fall through to CSV rebuild

    # ── Build from CSVs ────────────────────────────────────────
    if not os.path.isdir(folder):
        return pd.DataFrame(), "missing"

    df = _build_parquet_from_folder(folder, cache_dir, date_str)
    return df, "csv"


def read_uploaded_file(f) -> pd.DataFrame:
    for enc in ["utf-8", "latin-1", "cp1252"]:
        try:
            f.seek(0)
            df = pd.read_csv(f, encoding=enc, low_memory=False, dtype=str)
            df.columns = df.columns.str.strip()
            keep = [c for c in df.columns if c in NEEDED_COLS]
            if keep:
                df = df[keep]
            return df
        except UnicodeDecodeError:
            continue
    return pd.DataFrame()


def safe_num(df: pd.DataFrame, col: str) -> pd.Series:
    if col in df.columns:
        return pd.to_numeric(df[col], errors="coerce").fillna(0)
    return pd.Series([0.0] * len(df), index=df.index)


def make_card(label: str, value, css: str, is_money=False, is_qty=False) -> str:
    if is_money:
        v = f"₹{value:,.2f}"
    elif is_qty:
        v = f"{int(value):,}"
    else:
        v = str(value)
    return (
        f'<div class="card {css}">'
        f'<div class="card-label">{label}</div>'
        f'<div class="card-value">{v}</div>'
        f'</div>'
    )


def apply_filters(df: pd.DataFrame) -> pd.DataFrame:
    """Apply NET and segment filters. Fast vectorised operations."""
    if df.empty:
        return df

    if filter_net and COL["day_or_net"] in df.columns:
        col_vals = df[COL["day_or_net"]].astype(str).str.strip().str.lower()
        df = df[col_vals == "net"]

    if filter_seg != "ALL" and COL["segment"] in df.columns:
        col_vals = df[COL["segment"]].astype(str).str.strip().str.upper()
        df = df[col_vals == filter_seg.upper()]

    return df.reset_index(drop=True)


def color_val(val):
    try:
        v = float(val)
        if v > 0: return "color:#1b5e20; font-weight:700"
        if v < 0: return "color:#b71c1c; font-weight:700"
    except Exception:
        pass
    return ""


# ─────────────────────────────────────────────────────────────
#  DISPLAY: SINGLE CLIENT
# ─────────────────────────────────────────────────────────────
def display_client(df: pd.DataFrame, client_code: str):
    if COL["client"] in df.columns:
        # Vectorised filter — fast on large DFs
        mask = df[COL["client"]].astype(str).str.upper() == client_code.upper()
        cdf  = df[mask].copy()
    else:
        cdf = df.copy()

    if cdf.empty:
        st.error(f"❌ Client **{client_code}** not found in this data.")
        return

    cdf = apply_filters(cdf)
    if cdf.empty:
        st.warning(
            "Data found but filtered out. Try disabling "
            "**'Show only NET rows'** or changing Segment in sidebar."
        )
        return

    total_buy_qty  = safe_num(cdf, COL["buy_qty"]).sum()
    total_sell_qty = safe_num(cdf, COL["sell_qty"]).sum()
    net_qty        = safe_num(cdf, COL["net_qty"]).sum()
    total_buy_amt  = safe_num(cdf, COL["buy_amt"]).sum()
    total_sell_amt = safe_num(cdf, COL["sell_amt"]).sum()
    net_amt        = safe_num(cdf, COL["net_amt"]).sum()
    total_mtm      = safe_num(cdf, COL["mtm"]).sum()
    unrealized     = safe_num(cdf, COL["unrealized"]).sum()
    realized       = safe_num(cdf, COL["realized"]).sum()

    st.markdown(
        f'<div style="display:flex;align-items:center;margin-bottom:14px;">'
        f'  <span style="font-size:20px;font-weight:800;color:#0d47a1;">👤 {client_code}</span>'
        f'  <span style="font-size:13px;color:#888;margin-left:14px;">'
        f'    {len(cdf)} position(s) &nbsp;|&nbsp; {sel_date.strftime("%d %b %Y")}'
        f'  </span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sec-head">📦 Quantity Summary</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="card-row">'
        f'{make_card("🟢 Total Buy Qty",  total_buy_qty,  "c-buy",  is_qty=True)}'
        f'{make_card("🔴 Total Sell Qty", total_sell_qty, "c-sell", is_qty=True)}'
        f'{make_card("🔵 Net Qty",        net_qty,        "c-net",  is_qty=True)}'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sec-head">💰 Amount & P&L</div>', unsafe_allow_html=True)
    pnl_css = "c-buy" if total_mtm >= 0 else "c-sell"
    st.markdown(
        f'<div class="card-row">'
        f'{make_card("Buy Amount",     total_buy_amt,  "c-bamt", is_money=True)}'
        f'{make_card("Sell Amount",    total_sell_amt, "c-samt", is_money=True)}'
        f'{make_card("Net Amount",     net_amt,        "c-net",  is_money=True)}'
        f'{make_card("Total MTM",      total_mtm,      pnl_css,  is_money=True)}'
        f'{make_card("Unrealized MTM", unrealized,     "c-pnl",  is_money=True)}'
        f'{make_card("Realized MTM",   realized,       "c-pnl",  is_money=True)}'
        f'</div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div class="sec-head">📋 Position-wise Breakup</div>', unsafe_allow_html=True)

    DISP = [
        COL["symbol"], COL["opt_type"], COL["strike"],
        COL["product"], COL["lot"],
        COL["buy_qty"], COL["sell_qty"], COL["net_qty"],
        COL["buy_avg"], COL["sell_avg"], COL["bep"],
        COL["buy_amt"], COL["sell_amt"], COL["net_amt"],
        COL["unrealized"], COL["realized"], COL["mtm"],
    ]
    valid = [c for c in DISP if c in cdf.columns]
    tbl   = cdf[valid].copy().reset_index(drop=True)

    RENAME = {
        COL["symbol"]:     "Symbol",
        COL["opt_type"]:   "Type",
        COL["strike"]:     "Strike",
        COL["product"]:    "Product",
        COL["lot"]:        "Lot",
        COL["buy_qty"]:    "Buy Qty",
        COL["sell_qty"]:   "Sell Qty",
        COL["net_qty"]:    "Net Qty",
        COL["buy_avg"]:    "Buy Avg",
        COL["sell_avg"]:   "Sell Avg",
        COL["bep"]:        "BEP",
        COL["buy_amt"]:    "Buy Amt (₹)",
        COL["sell_amt"]:   "Sell Amt (₹)",
        COL["net_amt"]:    "Net Amt (₹)",
        COL["unrealized"]: "Unrealized",
        COL["realized"]:   "Realized",
        COL["mtm"]:        "MTM (₹)",
    }
    tbl.rename(columns={k: v for k, v in RENAME.items() if k in tbl.columns}, inplace=True)

    NUM_COLS = [
        "Buy Qty", "Sell Qty", "Net Qty", "Buy Avg", "Sell Avg", "BEP",
        "Buy Amt (₹)", "Sell Amt (₹)", "Net Amt (₹)",
        "Unrealized", "Realized", "MTM (₹)", "Strike", "Lot",
    ]
    for c in NUM_COLS:
        if c in tbl.columns:
            tbl[c] = pd.to_numeric(tbl[c], errors="coerce")

    COLOR_COLS = ["Net Qty", "MTM (₹)", "Unrealized", "Realized", "Net Amt (₹)"]
    styled = tbl.style
    for c in COLOR_COLS:
        if c in tbl.columns:
            styled = styled.applymap(color_val, subset=[c])

    fmt = {}
    for c in ["Buy Avg", "Sell Avg", "BEP"]:
        if c in tbl.columns: fmt[c] = "{:.2f}"
    for c in ["Buy Amt (₹)", "Sell Amt (₹)", "Net Amt (₹)", "Unrealized", "Realized", "MTM (₹)"]:
        if c in tbl.columns: fmt[c] = "{:,.2f}"
    for c in ["Buy Qty", "Sell Qty", "Net Qty", "Strike", "Lot"]:
        if c in tbl.columns: fmt[c] = "{:,.0f}"
    styled = styled.format(fmt, na_rep="-")

    st.dataframe(styled, use_container_width=True, height=min(80 + len(tbl) * 38, 520))

    # ── CE / PE / FUT breakup ──────────────────────────────────
    if "Type" in tbl.columns and "MTM (₹)" in tbl.columns:
        st.markdown('<div class="sec-head">📈 Option Type Breakup</div>', unsafe_allow_html=True)
        agg = {"Positions": ("Symbol", "count")}
        for c in ["Buy Qty", "Sell Qty", "Net Qty", "MTM (₹)"]:
            if c in tbl.columns:
                agg[c] = (c, "sum")
        grp = tbl.groupby("Type").agg(**agg).reset_index()

        grp_style = grp.style
        for c in ["Net Qty", "MTM (₹)"]:
            if c in grp.columns:
                grp_style = grp_style.applymap(color_val, subset=[c])
        grp_fmt = {}
        if "MTM (₹)" in grp.columns:   grp_fmt["MTM (₹)"]  = "{:,.2f}"
        for c in ["Buy Qty", "Sell Qty", "Net Qty"]:
            if c in grp.columns: grp_fmt[c] = "{:,.0f}"
        grp_style = grp_style.format(grp_fmt, na_rep="-")
        st.dataframe(grp_style, use_container_width=True, height=140)

    st.markdown("")
    st.download_button(
        label=f"⬇️  Download {client_code} positions as CSV",
        data=cdf.to_csv(index=False).encode("utf-8"),
        file_name=f"netwise_{client_code}_{date_str}.csv",
        mime="text/csv",
    )


# ─────────────────────────────────────────────────────────────
#  DISPLAY: ALL CLIENTS NET POSITION (Aggregate View)
# ─────────────────────────────────────────────────────────────
def display_all_clients_net(df: pd.DataFrame):
    """Show aggregate net position across all clients in the folder."""
    cdf = apply_filters(df.copy())
    if cdf.empty:
        st.warning("No data after filters.")
        return

    # ── Cast numeric cols once ────────────────────────────────
    NUM_KEYS = ["buy_qty", "sell_qty", "net_qty", "buy_amt", "sell_amt",
                "net_amt", "mtm", "unrealized", "realized"]
    sum_cols = []
    for k in NUM_KEYS:
        c = COL[k]
        if c in cdf.columns:
            cdf[c] = pd.to_numeric(cdf[c], errors="coerce").fillna(0)
            sum_cols.append(c)

    if not sum_cols:
        st.error("Required numeric columns not found in data.")
        return

    # ── Groupby: sum numerics + count positions ───────────────
    agg_spec = {c: "sum" for c in sum_cols}

    sym_col = COL["symbol"]
    if sym_col in cdf.columns:
        # count positions separately, then merge
        pos_count = cdf.groupby(COL["client"], dropna=False)[sym_col].count().rename("Positions")
        summary   = cdf.groupby(COL["client"], dropna=False).agg(agg_spec).reset_index()
        summary   = summary.merge(pos_count, on=COL["client"], how="left")
    else:
        summary = cdf.groupby(COL["client"], dropna=False).agg(agg_spec).reset_index()

    # ── Rename ────────────────────────────────────────────────
    rename_map = {
        COL["client"]:     "Client",
        COL["buy_qty"]:    "Buy Qty",
        COL["sell_qty"]:   "Sell Qty",
        COL["net_qty"]:    "Net Qty",
        COL["buy_amt"]:    "Buy Amt (₹)",
        COL["sell_amt"]:   "Sell Amt (₹)",
        COL["net_amt"]:    "Net Amt (₹)",
        COL["mtm"]:        "MTM (₹)",
        COL["unrealized"]: "Unrealized",
        COL["realized"]:   "Realized",
    }
    summary.rename(columns={k: v for k, v in rename_map.items() if k in summary.columns}, inplace=True)

    # Sort by MTM desc
    if "MTM (₹)" in summary.columns:
        summary.sort_values("MTM (₹)", ascending=False, inplace=True)
    summary.reset_index(drop=True, inplace=True)

    # ── Summary cards ─────────────────────────────────────────
    total_clients = len(summary)
    total_mtm     = cdf[COL["mtm"]].sum() if COL["mtm"] in cdf.columns else 0
    total_pos     = len(cdf)
    pnl_css       = "c-buy" if total_mtm >= 0 else "c-sell"

    st.markdown('<div class="sec-head">🌐 All Clients — Aggregate Net Position</div>', unsafe_allow_html=True)
    st.markdown(
        f'<div class="card-row">'
        f'{make_card("👥 Total Clients",   total_clients, "c-files")}'
        f'{make_card("📋 Total Positions", total_pos,     "c-net",  is_qty=True)}'
        f'{make_card("📊 Net MTM",         total_mtm,     pnl_css,  is_money=True)}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ── Style & display ───────────────────────────────────────
    COLOR_COLS = ["Net Qty", "MTM (₹)", "Unrealized", "Realized", "Net Amt (₹)"]
    styled = summary.style
    for c in COLOR_COLS:
        if c in summary.columns:
            styled = styled.applymap(color_val, subset=[c])

    fmt = {}
    for c in ["Buy Amt (₹)", "Sell Amt (₹)", "Net Amt (₹)", "Unrealized", "Realized", "MTM (₹)"]:
        if c in summary.columns: fmt[c] = "{:,.2f}"
    for c in ["Buy Qty", "Sell Qty", "Net Qty", "Positions"]:
        if c in summary.columns: fmt[c] = "{:,.0f}"
    styled = styled.format(fmt, na_rep="-")

    st.dataframe(styled, use_container_width=True, height=min(80 + len(summary) * 36, 600))

    st.download_button(
        label="⬇️  Download All Clients Net Position CSV",
        data=summary.to_csv(index=False).encode("utf-8"),
        file_name=f"netwise_all_{date_str}.csv",
        mime="text/csv",
    )



# ─────────────────────────────────────────────────────────────
#  ALL-DATES LOADER & SYMBOL NET POSITION DISPLAY
# ─────────────────────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def load_all_dates_data(base_path: str, cache_dir: str) -> pd.DataFrame:
    """
    Scan every YYYYMMDD sub-folder under base_path.
    For each date: use parquet cache if available, else read CSVs.
    Combine and return a single DataFrame with a 'TradeDate' column.
    """
    if not os.path.isdir(base_path):
        return pd.DataFrame()

    date_folders = sorted([
        d for d in os.listdir(base_path)
        if os.path.isdir(os.path.join(base_path, d)) and d.isdigit() and len(d) == 8
    ])

    frames = []
    for ds in date_folders:
        folder_path = os.path.join(base_path, ds)
        pq_path     = _parquet_path(cache_dir, ds)

        df_date = pd.DataFrame()
        # Try parquet first
        if os.path.isfile(pq_path):
            try:
                df_date = pd.read_parquet(pq_path, engine="pyarrow")
            except Exception:
                df_date = pd.DataFrame()

        # Fall back to CSVs
        if df_date.empty:
            df_date = _build_parquet_from_folder(folder_path, cache_dir, ds)

        if not df_date.empty:
            df_date["TradeDate"] = ds          # tag with date string YYYYMMDD
            frames.append(df_date)

    if not frames:
        return pd.DataFrame()

    return pd.concat(frames, ignore_index=True)


def display_symbol_net_all_dates(df_full: pd.DataFrame, base_path: str, client_code: str = ""):
    """
    Show symbol-wise aggregated net position across ALL loaded dates.
    If client_code is given → filter to that client first and show
    a richer per-client view (per-date P&L timeline + full position log).
    """
    # ── Client filter (if provided) ───────────────────────────
    is_client_mode = bool(client_code)
    if is_client_mode and COL["client"] in df_full.columns:
        mask = df_full[COL["client"]].astype(str).str.upper() == client_code.upper()
        df_full = df_full[mask].copy()
        if df_full.empty:
            st.error(
                f"❌ Client **{client_code}** not found in any date folder.\n\n"
                "Check the client code or ensure data exists across the loaded dates."
            )
            return

    cdf = apply_filters(df_full.copy())
    if cdf.empty:
        st.warning("Data found but filtered out — try disabling **'Show only NET rows'** or changing Segment.")
        return

    NUM_KEYS = ["buy_qty", "sell_qty", "net_qty", "buy_amt", "sell_amt",
                "net_amt", "mtm", "unrealized", "realized"]
    sum_cols = []
    for k in NUM_KEYS:
        c = COL[k]
        if c in cdf.columns:
            cdf[c] = pd.to_numeric(cdf[c], errors="coerce").fillna(0)
            sum_cols.append(c)

    sym_col  = COL["symbol"]
    date_col = "TradeDate"

    if sym_col not in cdf.columns:
        st.error("TradingSymbol column not found in data.")
        return

    agg_spec = {c: "sum" for c in sum_cols}

    # ── Helper: format date string YYYYMMDD → dd Mon YYYY ─────
    def fmt_date(s):
        try:
            return pd.to_datetime(str(s), format="%Y%m%d").strftime("%d %b %Y")
        except Exception:
            return s

    rename_map = {
        sym_col:           "Symbol",
        COL["opt_type"]:   "Type",
        COL["strike"]:     "Strike",
        COL["buy_qty"]:    "Buy Qty",
        COL["sell_qty"]:   "Sell Qty",
        COL["net_qty"]:    "Net Qty",
        COL["buy_avg"]:    "Buy Avg",
        COL["sell_avg"]:   "Sell Avg",
        COL["bep"]:        "BEP",
        COL["buy_amt"]:    "Buy Amt (₹)",
        COL["sell_amt"]:   "Sell Amt (₹)",
        COL["net_amt"]:    "Net Amt (₹)",
        COL["mtm"]:        "MTM (₹)",
        COL["unrealized"]: "Unrealized",
        COL["realized"]:   "Realized",
    }

    COLOR_COLS = ["Net Qty", "MTM (₹)", "Unrealized", "Realized", "Net Amt (₹)"]

    fmt = {}
    for c in ["Buy Amt (₹)", "Sell Amt (₹)", "Net Amt (₹)", "MTM (₹)", "Unrealized", "Realized",
              "Buy Avg", "Sell Avg", "BEP"]:
        fmt[c] = "{:,.2f}"
    for c in ["Buy Qty", "Sell Qty", "Net Qty", "Strike"]:
        fmt[c] = "{:,.0f}"

    # ── Compute aggregates ────────────────────────────────────
    n_dates   = cdf[date_col].nunique() if date_col in cdf.columns else "?"
    n_symbols = cdf[sym_col].nunique()
    total_mtm = cdf[COL["mtm"]].sum() if COL["mtm"] in cdf.columns else 0
    pnl_css   = "c-buy" if total_mtm >= 0 else "c-sell"

    # ── Header ────────────────────────────────────────────────
    if is_client_mode:
        st.markdown(
            f'<div style="display:flex;align-items:center;margin-bottom:14px;">'
            f'  <span style="font-size:20px;font-weight:800;color:#0d47a1;">👤 {client_code}</span>'
            f'  <span style="font-size:13px;color:#888;margin-left:14px;">'
            f'    All Dates &nbsp;|&nbsp; {n_dates} date(s) &nbsp;|&nbsp; {n_symbols} symbol(s)'
            f'  </span>'
            f'</div>',
            unsafe_allow_html=True,
        )
        total_buy_qty  = cdf[COL["buy_qty"]].sum()  if COL["buy_qty"]  in cdf.columns else 0
        total_sell_qty = cdf[COL["sell_qty"]].sum()  if COL["sell_qty"] in cdf.columns else 0
        unrealized     = cdf[COL["unrealized"]].sum() if COL["unrealized"] in cdf.columns else 0
        realized       = cdf[COL["realized"]].sum()   if COL["realized"]   in cdf.columns else 0

        st.markdown('<div class="sec-head">📦 Quantity Summary (All Dates)</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="card-row">'
            f'{make_card("🟢 Total Buy Qty",  total_buy_qty,  "c-buy",  is_qty=True)}'
            f'{make_card("🔴 Total Sell Qty", total_sell_qty, "c-sell", is_qty=True)}'
            f'{make_card("📅 Dates Active",   n_dates,        "c-date")}'
            f'{make_card("🔤 Symbols",        n_symbols,      "c-files")}'
            f'</div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div class="sec-head">💰 P&L Summary (All Dates)</div>', unsafe_allow_html=True)
        st.markdown(
            f'<div class="card-row">'
            f'{make_card("📊 Total MTM",      total_mtm,  pnl_css,  is_money=True)}'
            f'{make_card("📈 Unrealized MTM", unrealized, "c-pnl",  is_money=True)}'
            f'{make_card("✅ Realized MTM",   realized,   "c-pnl",  is_money=True)}'
            f'</div>',
            unsafe_allow_html=True,
        )
    else:
        n_clients = cdf[COL["client"]].nunique() if COL["client"] in cdf.columns else "?"
        st.markdown(
            '<div class="sec-head">📅 All Dates — Symbol-wise Net Position</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div class="card-row">'
            f'{make_card("📅 Dates Loaded", n_dates,   "c-date")}'
            f'{make_card("🔤 Symbols",      n_symbols, "c-files")}'
            f'{make_card("👥 Clients",      n_clients, "c-net")}'
            f'{make_card("📊 Total MTM",    total_mtm, pnl_css,  is_money=True)}'
            f'</div>',
            unsafe_allow_html=True,
        )

    # ══════════════════════════════════════════════════════════
    #  SECTION 1 — Symbol-wise aggregate (all dates combined)
    # ══════════════════════════════════════════════════════════
    st.markdown('<div class="sec-head">🔤 Symbol-wise Net Position (All Dates Combined)</div>',
                unsafe_allow_html=True)

    grp = cdf.groupby(sym_col, dropna=False)
    sym_df = grp.agg(agg_spec).reset_index()

    extra_agg = {}
    if not is_client_mode and COL["client"] in cdf.columns:
        extra_agg["Clients"] = pd.NamedAgg(column=COL["client"], aggfunc="nunique")
    if date_col in cdf.columns:
        extra_agg["Dates Active"] = pd.NamedAgg(column=date_col, aggfunc="nunique")
    if extra_agg:
        sym_df = sym_df.merge(grp.agg(**extra_agg).reset_index(), on=sym_col, how="left")

    if COL["opt_type"] in cdf.columns:
        sym_df = sym_df.merge(
            cdf.groupby(sym_col)[COL["opt_type"]].first().reset_index(),
            on=sym_col, how="left"
        )

    sym_df.rename(columns={k: v for k, v in rename_map.items() if k in sym_df.columns}, inplace=True)
    if "Net Qty" in sym_df.columns:
        sym_df.sort_values("Net Qty", ascending=False, key=abs, inplace=True)
    sym_df.reset_index(drop=True, inplace=True)

    styled = sym_df.style
    for c in COLOR_COLS:
        if c in sym_df.columns:
            styled = styled.applymap(color_val, subset=[c])
    styled = styled.format({k: v for k, v in fmt.items() if k in sym_df.columns}, na_rep="-")
    st.dataframe(styled, use_container_width=True, height=min(80 + len(sym_df) * 36, 520))

    dl_fname = f"netwise_{client_code}_allDates_symbol.csv" if is_client_mode else "netwise_symbol_allDates.csv"
    st.download_button(
        label="⬇️  Download Symbol Net Position CSV",
        data=sym_df.to_csv(index=False).encode("utf-8"),
        file_name=dl_fname,
        mime="text/csv",
        key="dl_sym_agg",
    )

    # ══════════════════════════════════════════════════════════
    #  SECTION 2 — Date-wise P&L timeline (client mode: always open)
    # ══════════════════════════════════════════════════════════
    if date_col in cdf.columns:
        date_agg = cdf.groupby(date_col, dropna=False).agg(agg_spec).reset_index()
        date_agg.rename(columns={k: v for k, v in rename_map.items() if k in date_agg.columns}, inplace=True)
        date_agg.rename(columns={date_col: "Date"}, inplace=True)
        if "Date" in date_agg.columns:
            date_agg["Date"] = date_agg["Date"].apply(fmt_date)
        date_agg.sort_values("Date", inplace=True)
        date_agg.reset_index(drop=True, inplace=True)

        with st.expander("📆 Date-wise P&L Timeline", expanded=is_client_mode):
            ds_timeline = date_agg.style
            for c in COLOR_COLS:
                if c in date_agg.columns:
                    ds_timeline = ds_timeline.applymap(color_val, subset=[c])
            ds_timeline = ds_timeline.format({k: v for k, v in fmt.items() if k in date_agg.columns}, na_rep="-")
            st.dataframe(ds_timeline, use_container_width=True,
                         height=min(80 + len(date_agg) * 36, 480))
            st.download_button(
                label="⬇️  Download Date-wise P&L CSV",
                data=date_agg.to_csv(index=False).encode("utf-8"),
                file_name=f"netwise_{client_code}_datewise_pnl.csv" if is_client_mode else "netwise_datewise_pnl.csv",
                mime="text/csv",
                key="dl_date_pnl",
            )

    # ══════════════════════════════════════════════════════════
    #  SECTION 3 — Date × Symbol breakup (client mode: always open)
    # ══════════════════════════════════════════════════════════
    if date_col in cdf.columns:
        date_sym = cdf.groupby([date_col, sym_col], dropna=False).agg(agg_spec).reset_index()

        # Bring in buy_avg / sell_avg / bep / opt_type / strike if they exist
        for extra_col_key in ["buy_avg", "sell_avg", "bep", "opt_type", "strike"]:
            ec = COL.get(extra_col_key)
            if ec and ec in cdf.columns:
                avg_vals = (
                    cdf.groupby([date_col, sym_col])[ec]
                    .first()
                    .reset_index()
                )
                date_sym = date_sym.merge(avg_vals, on=[date_col, sym_col], how="left")

        date_sym.rename(columns={k: v for k, v in rename_map.items() if k in date_sym.columns}, inplace=True)
        date_sym.rename(columns={date_col: "Date"}, inplace=True)
        if "Date" in date_sym.columns:
            date_sym["Date"] = date_sym["Date"].apply(fmt_date)
        date_sym.sort_values(["Date", "Symbol"], inplace=True)
        date_sym.reset_index(drop=True, inplace=True)

        with st.expander("📋 Date × Symbol Full Position Log", expanded=is_client_mode):
            # Symbol search filter inside expander
            sym_search = st.text_input(
                "Filter by Symbol", placeholder="e.g. NIFTY or BANKNIFTY",
                key="sym_search_datewise"
            ).strip().upper()
            if sym_search and "Symbol" in date_sym.columns:
                date_sym = date_sym[date_sym["Symbol"].str.upper().str.contains(sym_search, na=False)]

            ds2 = date_sym.style
            for c in COLOR_COLS:
                if c in date_sym.columns:
                    ds2 = ds2.applymap(color_val, subset=[c])
            ds2 = ds2.format({k: v for k, v in fmt.items() if k in date_sym.columns}, na_rep="-")
            st.dataframe(ds2, use_container_width=True,
                         height=min(80 + len(date_sym) * 36, 600))
            st.download_button(
                label="⬇️  Download Date × Symbol CSV",
                data=date_sym.to_csv(index=False).encode("utf-8"),
                file_name=f"netwise_{client_code}_datewise_symbol.csv" if is_client_mode else "netwise_datewise_symbol.csv",
                mime="text/csv",
                key="dl_datewise_sym",
            )


# ─────────────────────────────────────────────────────────────
#  SEARCH BAR
# ─────────────────────────────────────────────────────────────
c1, c2, c3, c4 = st.columns([4, 1, 1, 1])
with c1:
    client_input = st.text_input(
        "Client Code", placeholder="e.g. GDLP1S332  (leave blank to see ALL clients)",
        label_visibility="collapsed",
    ).strip().upper()
with c2:
    search_btn = st.button("Search 🔍", type="primary", use_container_width=True)
with c3:
    show_all = st.button("All Clients 📋", use_container_width=True)
with c4:
    show_all_dates = st.button("All Dates 📅", use_container_width=True,
                               help="Net position by Symbol across ALL date folders")

st.markdown("<hr>", unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────
#  DATA LOADING & DISPLAY
# ─────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────
#  Helper: shared all-dates loader + display block
# ─────────────────────────────────────────────────────────────
def _run_all_dates_mode(client_code: str = ""):
    """Load all date folders and call display_symbol_net_all_dates."""
    if not os.path.isdir(base_path):
        st.error(
            f"❌ Base directory not found: `{base_path}`\n\n"
            "Check **Base Directory** in the sidebar."
        )
        return
    date_dirs = sorted([
        d for d in os.listdir(base_path)
        if os.path.isdir(os.path.join(base_path, d)) and d.isdigit() and len(d) == 8
    ])
    if not date_dirs:
        st.error(f"❌ No date sub-folders (YYYYMMDD) found under `{base_path}`")
        return
    with st.spinner(
        f"⏳ Loading **{len(date_dirs)} date folder(s)**"
        + (f" for client **{client_code}**" if client_code else "")
        + " — using parquet cache where available…"
    ):
        df_multi = load_all_dates_data(base_path, cache_dir)

    if df_multi.empty:
        st.error("❌ No data found across any date folder.")
        return

    total_rows   = len(df_multi)
    n_dates      = df_multi["TradeDate"].nunique() if "TradeDate" in df_multi.columns else len(date_dirs)
    n_clients    = df_multi[COL["client"]].nunique() if COL["client"] in df_multi.columns else "?"
    client_badge = f'&nbsp; 👤 <b>{client_code}</b> &nbsp;|&nbsp;' if client_code else ""
    st.markdown(
        f'<div style="font-size:13px;color:#666;margin-bottom:10px;">'
        f'  <span class="cache-badge">⚡ Multi-date Load</span>'
        f'  {client_badge}'
        f'  &nbsp; <b>{total_rows:,}</b> rows &nbsp;|&nbsp;'
        f'  <b>{n_dates}</b> dates &nbsp;|&nbsp;'
        f'  <b>{n_clients}</b> clients'
        f'</div>',
        unsafe_allow_html=True,
    )
    display_symbol_net_all_dates(df_multi, base_path, client_code=client_code)


# ── Mode A: Uploaded CSV fallback ────────────────────────────
if uploaded is not None:
    with st.spinner("Reading uploaded file…"):
        df_up = read_uploaded_file(uploaded)

    if df_up.empty:
        st.error("Could not read the uploaded file.")
    else:
        fname       = uploaded.name.upper()
        auto_client = ""
        if "AR_" in fname:
            auto_client = fname.split("AR_")[-1].replace(".CSV", "")

        use_client = client_input or auto_client
        if not use_client:
            st.info("Enter a client code in the search bar above, or click **All Clients**.")
            st.dataframe(df_up.head(15), use_container_width=True)
        else:
            display_client(df_up, use_client)

# ── Mode B-allDates: Client entered + Date Mode = "All Dates" ─
elif client_input and search_mode == "All Dates":
    _run_all_dates_mode(client_code=client_input)

# ── Mode B: Single Date — client search OR all-clients button ─
elif (client_input or show_all) and search_mode == "Single Date":

    if not os.path.isdir(folder) and not os.path.isfile(_parquet_path(cache_dir, date_str)):
        st.error(
            f"❌ Folder not found: `{folder}`\n\n"
            "Check **Base Directory** and **Date** in the sidebar, "
            "or upload the CSV directly."
        )
    else:
        pq_exists = os.path.isfile(_parquet_path(cache_dir, date_str))
        source_label_hint = "parquet cache" if (pq_exists and not force_rebuild) else "CSV files"

        with st.spinner(
            f"⚡ Loading from **{source_label_hint}** for `{sel_date.strftime('%d %b %Y')}`…"
        ):
            df_all, source = load_folder_data(
                folder, cache_dir, date_str,
                _force=force_rebuild,
            )

        if df_all.empty:
            st.error(
                f"❌ No netwise data found.\n\n"
                f"Folder checked: `{folder}`"
            )
        else:
            if source == "parquet":
                badge = '<span class="cache-badge">⚡ Parquet Cache</span>'
            elif source == "csv":
                badge = '<span class="csv-badge">📄 Built from CSV → cached</span>'
            else:
                badge = ""

            total_rows = len(df_all)
            n_clients  = df_all[COL["client"]].nunique() if COL["client"] in df_all.columns else "?"

            st.markdown(
                f'<div style="font-size:13px;color:#666;margin-bottom:10px;">'
                f'  {badge}'
                f'  &nbsp; <b>{total_rows:,}</b> total rows &nbsp;|&nbsp;'
                f'  <b>{n_clients}</b> clients &nbsp;|&nbsp;'
                f'  📅 {sel_date.strftime("%d %b %Y")}'
                f'</div>',
                unsafe_allow_html=True,
            )

            if client_input:
                display_client(df_all, client_input)
            else:
                display_all_clients_net(df_all)

# ── Mode C: "All Dates" button (no specific client) ───────────
elif show_all_dates:
    _run_all_dates_mode(client_code=client_input)

else:
    st.markdown("""
    <div style="text-align:center; padding:60px 20px; color:#aaa;">
        <div style="font-size:52px;">🔍</div>
        <div style="font-size:18px; font-weight:600; color:#888; margin-top:12px;">
            Enter a Client Code and click Search,<br>
            or click <b>All Clients</b> to see aggregate net positions,<br>
            or click <b>All Dates</b> to see symbol-wise net across all date folders
        </div>
        <div style="font-size:13px; margin-top:12px; color:#aaa;">
            💡 <b>Date Mode = All Dates</b> → client search returns all-date net positions with symbol breakup<br>
            💡 <b>Date Mode = Single Date</b> → client search returns that day's positions only
        </div>
        <div style="font-size:13px; margin-top:8px; color:#bbb;">
            e.g. &nbsp;<code style="background:#f5f5f5;padding:2px 8px;border-radius:4px;">GDLP1S332</code>
        </div>
        <div style="font-size:12px; margin-top:16px; color:#ccc;">
            ⚡ Parquet cache enabled — first load builds cache, subsequent loads are instant
        </div>
    </div>
    """, unsafe_allow_html=True)