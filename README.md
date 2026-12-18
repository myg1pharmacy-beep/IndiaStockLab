# India Stock Lab: full build

A Streamlit app for India (NSE/BSE) and US markets: market direction, news and Reddit research,
catalyst screens (CANSLIM, PEAD, big orders, demergers), a full Stock Evaluation screen (interactive chart with log-scale volume, ratings, financials), a playbook with entry and exit plans,
positions, watchlist, favorite links, and a plain-English glossary.

## Files (all must sit in the same folder, at the top level of the repo)

| File | What it does |
| :--- | :--- |
| `app.py` | The app: pages, navigation, trading gate |
| `engine.py` | Calculations: regime, RS, patterns, PEAD, sizing, exits |
| `markethistory.py` | Four-state market direction history (calibrated to MarketSmith India's Nifty dates) |
| `fundamentals.py` | Quarterly results tests from Yahoo Finance |
| `screener.py` | Reads a Screener.in export |
| `newsfeed.py` | Google News, publisher feeds, Groww, Reddit and stock-mention detection |
| `deals.py` | Reads NSE bulk and block deal files |
| `store.py` | Saves watchlist, links, positions, research and history to a file |
| `ui.py` | Styling, tooltips, glossary, page intros |
| `stockview.py` | Stock Evaluation page helpers: rating cards and the earlier chart helpers |
| `evalchart.py` | The interactive Stock Evaluation chart: price bars, 50/200-day averages, index overlay, RS line, log-scale volume with peak labels and average-volume line |
| `requirements.txt` | Python packages |
| `.streamlit/config.toml` | Optional theme (create it with GitHub: Add file, Create new file, name `.streamlit/config.toml`) |

## Deploy on Streamlit Community Cloud
1. Put every file above at the top level of a GitHub repo (the `.streamlit` folder is optional).
2. At share.streamlit.io choose the repo, the `main` branch and the main file `app.py`.
3. After any change: commit, then Manage app > Reboot, then refresh the browser (Ctrl+Shift+R).
4. The sidebar footer shows the build stamp, so you can confirm which version is running.

## Run on your own computer
```
pip install -r requirements.txt
streamlit run app.py
```
Saved data goes to `data/user_data.json` next to the app. On Streamlit Community Cloud that file is wiped on
restart, so use Saved Data > Download backup regularly.

## Optional secrets (Streamlit: Manage app > Settings > Secrets)
```
APP_PASSWORD = "choose-a-password"       # asks for a password before showing anything
REDDIT_CLIENT_ID = "..."                 # free Reddit API credentials, so the Reddit source works
REDDIT_CLIENT_SECRET = "..."
```

## Good to know
- Free Yahoo Finance data can be stale, limited or missing. If it fails, the app shows a warning, stays in research
  mode, and the pages that need no market data keep working. Verify any final candidate on your broker chart.
- New trades are allowed only when the market is in a confirmed uptrend (Playbook is locked otherwise).
- Educational tool, not investment advice. Backtest before using real money.
