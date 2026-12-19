import streamlit as st
from storage import (
    LIST_KEYS,
    load_list,
    log_friction,
    save_list,
    sync_supabase_to_sheets,
    verify_password,
)

st.set_page_config(page_title="Market Lab", layout="wide")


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


def core_lists_page() -> None:
    with st.sidebar:
        st.header("Persistence & Sync")
        mirror_sheets = st.toggle("Mirror saves to Google Sheets", value=True)
        if st.button("Sync Supabase -> Sheets"):
            st.json(sync_supabase_to_sheets())
        if st.button("Lock App"):
            st.session_state["authenticated"] = False
            st.rerun()

    # Hydrate session state once per session from Supabase (fallback: Google Sheets)
    for key in LIST_KEYS:
        state_key = f"store_{key}"
        if state_key not in st.session_state:
            data, _ = load_list(key, default=[], prefer="supabase")
            st.session_state[state_key] = data

    st.title("Core Lists (Persistent)")
    st.caption("Primary: Supabase | Secondary Mirror: Google Sheets (explicit saves only)")

    tabs = st.tabs([k.replace("_", " ").title() for k in LIST_KEYS] + ["Live Friction Log"])

    for tab, key in zip(tabs[:-1], LIST_KEYS):
        with tab:
            state_key = f"store_{key}"
            current = st.session_state[state_key]
            st.write(f"Items: {len(current)}")
            st.json(current[:20] if isinstance(current, list) else current)

            if st.button(f"Save {key}", key=f"save_{key}"):
                status = save_list(key, current, mirror_sheets=mirror_sheets)
                st.success(f"Saved `{key}` -> {status}")

    with tabs[-1]:
        st.subheader("Week of Live Use — Friction Log")
        cat = st.selectbox("Category", ["yahoo_gap", "groww", "digest", "ui", "other"])
        ticker = st.text_input("Ticker (optional)", placeholder="e.g. RELIANCE.NS or SME ticker")
        notes = st.text_area("What broke or looked wrong?")
        if st.button("Log Issue"):
            if notes.strip():
                res = log_friction(cat, notes, ticker)
                st.success(f"Logged -> {res}")
            else:
                st.warning("Add a short note before logging.")


require_password()

pg = st.navigation(
    [
        st.Page(core_lists_page, title="Core Lists", icon=":material/checklist:", default=True),
        st.Page("pages/pabrai_dhandho.py", title="Pabrai — Dhandho", icon=":material/balance:"),
    ]
)
pg.run()
