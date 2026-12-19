import pandas as pd
import streamlit as st
from storage import load_list, save_list, verify_password

st.set_page_config(page_title="Pabrai — Dhandho Framework", layout="wide")


def require_password() -> None:
    if st.session_state.get("authenticated"):
        return
    st.title("Locked Workspace")
    st.caption("Enter APP_PASSWORD configured in Streamlit Secrets.")
    pwd = st.text_input("Password", type="password")
    if st.button("Unlock", type="primary"):
        if verify_password(pwd):
            st.session_state["authenticated"] = True
            st.rerun()
        else:
            st.error("Invalid password or APP_PASSWORD is not set.")
    st.stop()


require_password()

st.title("Mohnish Pabrai — The Dhandho Investor")
st.caption("Asymmetric bets applied to Indian special situations (demergers, delistings, and buybacks).")

st.info(
    '**"Heads I win; tails I don't lose much."** — '
    "High upside if you're right, minimal permanent loss if you're wrong."
)

# 1. Core rule
st.header('1. The "Few Bets, Big Bets, Infrequent Bets" Rule')
col1, col2 = st.columns(2)
with col1:
    st.markdown(
        "**Extreme Concentration**

"
        "Unlike typical diversified mutual funds, Pabrai advocates holding **5–10 high-conviction ideas** "
        "(often allocating ~10% per position) rather than 40–50 stocks."
    )
with col2:
    st.markdown(
        "**Activity Is the Enemy**

"
        "You don't need a new idea every week. Most of the time you sit in cash or watchlists, "
        "waiting for a pitch that's unmistakably mispriced."
    )

# 2. Dhandho Checklist table
st.header("2. The Dhandho Checklist (Applied to Special Situations)")
st.write(
    "Pabrai actively hunts where **uncertainty is high, but actual risk is low**—"
    "the exact territory of corporate events:"
)

checklist_df = pd.DataFrame(
    [
        {
            "Pabrai Principle": "Invest in distressed/boring businesses",
            "How It Shows Up in Indian Markets": (
                "Overlooked mid/small-cap cyclicals, holding companies, or parent entities "
                "undergoing messy restructurings."
            ),
        },
        {
            "Pabrai Principle": 'Bet on "free" spin-offs (Joel Greenblatt link)',
            "How It Shows Up in Indian Markets": (
                "Demergers: Institutional funds are often forced to sell a newly listed spin-off "
                "simply because it's too small for their mandate—creating a temporary price disconnect "
                "unrelated to fundamentals."
            ),
        },
        {
            "Pabrai Principle": "Focus on arbitrage with a floor",
            "How It Shows Up in Indian Markets": (
                "Delistings & Tender Buybacks: Known floor prices, adjusted book value support, "
                "or small-shareholder acceptance ratios give you a quantifiable downside floor "
                '("tails I don't lose much").'
            ),
        },
        {
            "Pabrai Principle": "Simple businesses with high moats",
            "How It Shows Up in Indian Markets": (
                "Companies you can value on the back of a napkin—if you need a 20-tab Excel model "
                "to justify the price, pass."
            ),
        },
        {
            "Pabrai Principle": "Buy at a wide Margin of Safety",
            "How It Shows Up in Indian Markets": (
                "Looking for 1–2x forward earnings or below net cash / liquidation value during "
                "temporary panics or forced selling."
            ),
        },
    ]
)
st.dataframe(checklist_df, use_container_width=True, hide_index=True)

# 3. Shameless Cloning
st.header('3. "Shameless Cloning"')
st.write(
    "Pabrai openly argues that you don't need to reinvent the wheel. Track **13F filings** (in the US) "
    "or **bulk/block deals and shareholding patterns** (in India) of proven value investors, then run "
    "your own independent checklist on the stocks they are buying at similar or lower prices."
)

# 4. Exit Discipline
st.header("4. Two-Step Selling & Exit Discipline")
c1, c2 = st.columns(2)
with c1:
    st.markdown(
        "**When He Buys**

"
        "Aims to hold for **2–5 years** (or until the special-situation gap closes)."
    )
with c2:
    st.markdown(
        '**The "3-Year Rule"**

'
        "If a stock hasn't played out or moved toward intrinsic value after **2–3 years**, "
        "re-examine whether the thesis was flawed or simply delayed—and avoid falling in love with dead money."
    )

# 5. Screener.in Filter
st.header("5. Quick Screener.in Filter")
st.write(
    "Use this purely to generate a reading list, then inspect the balance sheet for hidden assets, "
    "demerger announcements, or promoter buying before committing capital."
)

screener_query = """Price to Earning < 10 AND
Price to book value < 1.5 AND
Debt to equity < 0.25 AND
Return on capital employed > 15 AND
Market Capitalization > 200"""
st.code(screener_query, language="text")

st.divider()

# Interactive Dhandho Checklist Evaluator -> saves straight into Analyze queue
st.subheader("Quick Dhandho Check (Add to Analyze Queue)")
with st.form("pabrai_check_form"):
    ticker = st.text_input("Ticker", placeholder="e.g. XYZ.NS")
    setup_type = st.selectbox(
        "Special Situation Type",
        ["Demerger / Spin-off", "Tender Buyback", "Delisting", "Distressed / Boring", "Cloning Idea"],
    )
    checks = {
        "Simple business (back-of-napkin valuation)": st.checkbox("Simple business (back-of-napkin valuation)"),
        "High uncertainty, low actual risk": st.checkbox("High uncertainty, low actual risk"),
        "Quantifiable downside floor / margin of safety": st.checkbox("Quantifiable downside floor / margin of safety"),
        "Forced selling or overlooked catalyst": st.checkbox("Forced selling or overlooked catalyst"),
        "Willing to hold 2–5 years (3-year review)": st.checkbox("Willing to hold 2–5 years (3-year review)"),
    }
    notes = st.text_area("Thesis / hidden assets / cloning source", placeholder="Optional notes...")
    submitted = st.form_submit_button("Evaluate & Add to Analyze Queue")

if submitted:
    if not ticker.strip():
        st.warning("Enter a ticker first.")
    else:
        score = sum(checks.values())
        entry = {
            "ticker": ticker.strip().upper(),
            "framework": "Pabrai Dhandho",
            "setup_type": setup_type,
            "score": f"{score}/5",
            "checks": checks,
            "notes": notes.strip(),
        }
        queue, _ = load_list("analyze_queue", default=[], prefer="supabase")
        if not isinstance(queue, list):
            queue = []
        queue.append(entry)
        res = save_list("analyze_queue", queue, mirror_sheets=True)
        st.success(f"Added `{entry['ticker']}` ({score}/5) to Analyze queue -> {res}")
