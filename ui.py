"""Look and feel, tooltips, glossary and plain-language page intros for India Stock Lab.
Edit the dictionaries below to change wording; no other code needs to change."""
import functools

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] {font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif;}
#MainMenu, footer {visibility: hidden;}
.block-container {padding-top: 2.2rem; max-width: 1320px;}
h1, h2, h3, h4 {font-weight: 700; letter-spacing: -0.015em;}
h2 {margin-top: .2rem;}
[data-testid="stMetric"] {background: rgba(127,127,127,.07); border: 1px solid rgba(127,127,127,.18);
  border-radius: 14px; padding: 12px 16px;}
[data-testid="stMetricLabel"] p {font-size: .74rem; text-transform: uppercase; letter-spacing: .05em; opacity: .75;}
[data-testid="stMetricValue"] {font-weight: 700;}
[data-testid="stExpander"] {border: 1px solid rgba(127,127,127,.22) !important; border-radius: 14px !important;
  background: rgba(127,127,127,.035);}
[data-testid="stDataFrame"] {border-radius: 12px; overflow: hidden; border: 1px solid rgba(127,127,127,.2);}
[data-testid="stAlert"] {border-radius: 12px;}
.stButton > button, .stDownloadButton > button {border-radius: 10px; font-weight: 600;}
.stButton > button[kind="primary"], button[data-testid="stBaseButton-primary"] {background: linear-gradient(135deg, #4f46e5, #7c3aed); border: 0; color: #fff;}
.stButton > button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover {filter: brightness(1.08);}
[data-testid="stTabs"] button[role="tab"] {font-weight: 600;}
/* sidebar */
[data-testid="stSidebar"] {border-right: 1px solid rgba(127,127,127,.2);}
[data-testid="stSidebar"] .block-container {padding-top: 1rem;}
[data-testid="stSidebar"] .stButton > button, [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {justify-content: flex-start; text-align: left; border: 0; background: transparent;
  padding: .32rem .65rem; font-weight: 500; box-shadow: none; width: 100%; min-height: 0;}
[data-testid="stSidebar"] .stButton > button:hover, [data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover {background: rgba(79,70,229,.10);}
[data-testid="stSidebar"] .stButton > button[kind="primary"], [data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {background: rgba(79,70,229,.16); color: #4f46e5; font-weight: 700;}
[data-testid="stSidebar"] .stButton button p {text-align: left; width: 100%;}
[data-testid="stSidebar"] .stButton > button:disabled {opacity: .45;}
.brand {display: flex; gap: .65rem; align-items: center; margin: .2rem 0 .6rem;}
.brand .logo {font-size: 1.9rem; line-height: 1;}
.brand .name {font-weight: 800; font-size: 1.28rem; line-height: 1.05; letter-spacing: -0.02em;}
.brand .tag {font-size: .72rem; opacity: .65; margin-top: .1rem;}
.nav-title {font-size: .66rem; letter-spacing: .13em; font-weight: 700; opacity: .5; margin: .95rem 0 .15rem .45rem;}
.side-status {border-radius: 12px; padding: .55rem .8rem; border: 1px solid rgba(127,127,127,.25); border-left: 5px solid var(--accent);
  background: rgba(127,127,127,.06); margin: .5rem 0 .3rem;}
.side-status .s-title {font-size: .68rem; opacity: .6; text-transform: uppercase; letter-spacing: .08em;}
.side-status .s-state {font-weight: 700; font-size: .95rem;}
.side-status .s-mode {font-size: .72rem; opacity: .75;}
/* top banner and cards */
.banner {display: flex; flex-wrap: wrap; gap: .5rem 1rem; align-items: center; padding: .7rem 1rem; border-radius: 14px;
  border: 1px solid rgba(127,127,127,.22); border-left: 6px solid var(--accent); background: rgba(127,127,127,.05); margin-bottom: .4rem;}
.banner .state {font-weight: 700;}
.pill {display: inline-block; padding: .12rem .6rem; border-radius: 999px; font-size: .7rem; font-weight: 800;
  letter-spacing: .06em; color: #fff; background: var(--accent);}
.card {border: 1px solid rgba(127,127,127,.22); border-radius: 16px; padding: 1rem 1.1rem; background: rgba(127,127,127,.05); height: 100%;}
.card .num {display: inline-flex; width: 1.7rem; height: 1.7rem; border-radius: 50%; background: #4f46e5; color: #fff;
  align-items: center; justify-content: center; font-weight: 700; margin-bottom: .4rem;}
.card h4 {margin: .1rem 0 .3rem;}
.sx-head {display: flex; flex-wrap: wrap; gap: .4rem 1.4rem; align-items: baseline; padding: .6rem 1rem; border-radius: 14px;
  border: 1px solid rgba(127,127,127,.22); background: rgba(127,127,127,.05); margin-bottom: .6rem;}
.sx-title {font-size: 1.25rem; font-weight: 600;}
.sx-vol {opacity: .85;}
.score-row {display: flex; gap: 1rem; align-items: center; margin: .4rem 0 .8rem;}
.score-badge {min-width: 3.2rem; height: 3.2rem; border-radius: 10px; display: flex; align-items: center; justify-content: center;
  color: #fff; font-weight: 800; font-size: 1.9rem;}
.score-text {font-size: .92rem; opacity: .9;}
.rate-row {display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: .8rem; margin: .4rem 0 1rem;}
.rate-card {border: 1px solid rgba(127,127,127,.22); border-radius: 12px; padding: .6rem .9rem; background: rgba(127,127,127,.05);}
.rate-label {font-size: .78rem; opacity: .75;}
.rate-val {font-size: 1.15rem; font-weight: 700; margin: .1rem 0 .35rem;}
.rate-bar {height: 5px; border-radius: 3px; background: rgba(127,127,127,.25); overflow: hidden;}
.rate-bar > div {height: 100%; border-radius: 3px;}
.intro {opacity: .78; margin: -.4rem 0 .9rem; font-size: .95rem;}
</style>
"""

# ------------------------------- tooltips on controls -------------------------------
TIPS = {
    "Market": "Choose the market to study. Each market has its own indexes, stock list and currency.",
    "Universe to scan": "The group of stocks the app scans for ideas. Nifty 500 = the 500 largest listed Indian companies.",
    "Total portfolio equity": "All the money you invest in shares: long-term core plus active sleeve. Risk per trade is measured on this number.",
    "Active sleeve": "The part of your money used for active stock picking. The playbook suggests 30-40%. The rest is your long-term core (for example index funds).",
    "Cash buffer inside the sleeve": "Money kept unspent inside the active sleeve, so you only deploy it on confirmed setups. Playbook: 25-35%.",
    "Max position": "The biggest single position as a % of the active sleeve. Playbook: 15-20%. Small SME stocks are capped at 5%.",
    "Market regime rule": "How the quick market check works. 'Playbook' = the benchmark index is above a rising 50-day average. 'Strict' also needs it above the 200-day average.",
    "Allow trading when the market is under pressure": "Off by default. When on, new trades are allowed in an 'uptrend under pressure' at half the normal risk.",
    "Override": "Not recommended. Unlocks trading pages when the market is not in a confirmed uptrend, at half risk. Most stocks fall with the market.",
    "Risk per trade": "The most you accept losing on one trade if your stop-loss is hit, as a % of total equity. Typical range 0.5-1.5%.",
    "Max stop-loss": "A stop-loss is the price at which you sell to limit a loss. This is the widest distance below your buy price you will accept (7-8% is the classic limit).",
    "Stocks to scan": "How many stocks from the list to analyse. Fewer is faster on the first load.",
    "Or upload your own universe": "Optional. A CSV with a 'Symbol' column (and optionally 'Industry') replaces the built-in stock list.",
    "Index history file": "Upload an index history (Date, Price, Open, High, Low, Vol., Change %) as CSV or tab-separated text, for example from Investing.com.",
    "Add to the watchlist": "A watchlist is your list of stocks to follow and act on when the market turns.",
    "Index": "An index is a basket of stocks that measures the market. Pick which one to look at.",
    "Data source": "Yahoo Finance is automatic. Uploading an Investing.com file gives exact index volume, which matches MarketSmith best.",
    "Min RS rating": "RS (Relative Strength) rating, 1-99: how a stock's 3-12 month price gain compares with the other stocks scanned. 80+ are the market leaders.",
    "Min traded value": "Average money traded per day. Low values mean the stock is hard to buy or sell at a fair price (poor liquidity).",
    "Uptrend only": "Keep only stocks whose price is above their 50-day average, which is above their 200-day average.",
    "RS line at 52-wk high": "The RS line compares a stock with its index. A new high means the stock is beating the market more than ever in the last year.",
    "Patterns": "Base patterns are tight price shapes that often come before a breakout: cup with handle, double bottom, flat base, VCP (Volatility Contraction Pattern).",
    "Distribution days for 'under pressure'": "Number of distribution days (index down 0.2%+ on higher volume) that turns a confirmed uptrend into 'under pressure'.",
    "Distribution days for 'correction'": "Number of distribution days that turns the market into a correction.",
    "Follow-through gain": "A follow-through day is a strong rally day on higher volume. This is the smallest gain that counts (1.25% is the classic level).",
    "Rally attempt: sessions after the low": "A rally attempt starts on the first up-day this many sessions after the latest low.",
    "News window": "Only headlines from the last N days are used.",
    "Extra search": "Optional: add your own topic, for example 'defence stocks order'.",
    "Sources": "Where headlines come from. Each source is reported separately, so one failing source does not stop the scan.",
    "Look up NSE symbols": "Groww lists companies by name. This asks Yahoo for each company's NSE code (slower). Check the matches.",
    "Research these stocks": "Pick stocks from the buzz table to pull price, Playbook status and a CANSLIM check.",
    "Show the uptrend strategies anyway": "Shows the breakout strategies even though the market is not in a confirmed uptrend. Most breakouts fail in weak markets.",
    "Min price": "Ignore stocks priced below this.",
    "Max price": "Ignore stocks priced above this.",
    "Min market cap": "Market cap = share price x number of shares, the company's total value. Cr = crore (10 million); M = million.",
    "Max market cap": "Ignore companies larger than this (market cap = total value of all shares).",
    "Industries": "Limit results to these industries. Leave blank for all.",
    "Min volume vs 1-month average": "Today's volume divided by the average of the last month. 1.5x means 50% busier than normal, a sign big investors are active.",
    "Volume vs 1-month average": "Today's volume divided by the average of the last month. 1.5x means 50% busier than normal.",
    "Max stocks to fetch fundamentals for": "Company results are fetched one stock at a time, so keep this modest.",
    "Max stocks to check fundamentals for": "Company results are fetched one stock at a time, so keep this modest.",
    "Stocks to check fundamentals for": "Company results are fetched one stock at a time, so keep this modest.",
    "Strategies": "CANSLIM + volume breakout, PEAD (drift after earnings), Big orders (bulk/block deals or order wins), Demerger (a company split into two).",
    "Bulk deals file": "A bulk deal is a large trade (over 0.5% of a company's shares) reported by the exchange. Download the day's file from NSE.",
    "Block deals file": "A block deal is a single big trade (about Rs 25 Cr or more) done in a special window. Download the file from NSE.",
    "Also include order-win headlines": "Adds companies whose headlines say they won or bagged a big order.",
    "Include order-win headlines": "Adds companies whose headlines say they won or bagged a big order.",
    "Demerged / spun-off symbols": "A demerger splits a company in two. There is no free list, so type the stock symbols you know about.",
    "Defensive research": "Ideas for when the market is weak: leaders holding up, bases forming, strong industries, and quality stocks to accumulate for the core.",
    "Catalysts": "A catalyst is the reason a stock may move: CANSLIM (growth checklist), PEAD (drift after earnings), Big orders, or Demerger.",
    "Show catalysts": "Filter the table by catalyst.",
    "Status filter": "Entry signals and setups only hides stocks with no actionable setup.",
    "Or pick a stock to chart": "Use this if clicking a table row is awkward on your device.",
    "Stocks to analyze": "Symbols to build a full entry and exit plan for. Clicking 'Show the full entry and exit plan' in the pool fills this in.",
    "Trade horizon": "Swing / PEAD trades last 1-6 months. Compounders and demergers are held 6-18+ months with a wider trailing stop.",
    "Check CANSLIM fundamentals automatically": "Fetches quarterly results from Yahoo Finance to test earnings and sales growth, ROE (Return on Equity) and market cap.",
    "Colours": "Blue/magenta mimics MarketSmith; green/red is the classic look. Up days use the first colour, down days the second.",
    "Chart": "Bars show open, high, low and close as a vertical line with side ticks. Candles are the Japanese style.",
    "Period": "Daily or weekly bars. Weekly uses 10-week and 40-week averages (about 50 and 200 days).",
    "Range": "How much history to show.",
    "Log scale: price": "On a log scale equal percentage moves take equal space, which suits long histories.",
    "Log scale: volume": "On a log scale huge volume spikes no longer squash normal days, so quiet days stay visible. Default on.",
    "Overlay": "Draws the index on the price panel, rebased to the stock, so you can see whether the stock beats the market.",
    "RS line": "The RS (Relative Strength) line is the stock divided by the index. Rising means it is outperforming.",
    "Label price highs and lows": "Prints the price at each swing high and swing low.",
    "Label peak volume": "Prints the volume on the biggest volume days (4.13M = 4.13 million shares).",
    "21-day EMA": "A fast moving average (21-day Exponential Moving Average) often used as a trailing stop for swing trades.",
    "Show pivot": "Draws the pivot (the buy point) from the Playbook rules.",
    "Log scale": "A log scale spaces prices by percentage change, so equal moves look equal. Useful for long charts.",
    "Show the": "Overlay the index (rescaled to the stock's starting price) to see whether the stock is beating the market.",
    "Show the RS line": "The RS (Relative Strength) line is the stock divided by the index. Rising means the stock is outperforming.",
    "Load ratings": "Scans your stock list once so this stock can be ranked against the others.",
    "Symbol": "The stock's exchange code, for example RELIANCE (India) or AAPL (US).",
    "Add to watchlist": "A watchlist is your list of stocks to follow and act on when the market turns.",
    "Show members of": "Lists the stocks inside the chosen industry group.",
    "Snapshot": "A saved copy of an earlier research run, news scan, pool or market history.",
    "Restore from a backup": "Upload a backup file you downloaded earlier to bring back your watchlist, positions and saved research.",
    "Load saved positions": "Upload a positions CSV you saved earlier.",
    "MarketSmith rows": "One row per line: start date, end date, trend. Paste rows from MarketSmith India to compare with this app's history.",
    "Screener.in export": "Run the query on Screener.in, click Export, then upload the file here.",
    "...or paste NSE symbols": "Alternatively paste the NSE symbols of the stocks that passed your Screener.in query.",
    "Password": "Set by the app owner in the app's secrets.",
    # metrics
    "Close": "The last closing price.",
    "vs 50 SMA": "Is the index above its 50-day Simple Moving Average (the average closing price of the last 50 days)? Above = short-term trend is up.",
    "vs 200 SMA": "Is the index above its 200-day Simple Moving Average? Above = long-term trend is up.",
    "Distribution days (25)": "Days in the last 25 sessions the index fell 0.2%+ on higher volume than the day before, a sign big investors are selling. This app: 6 = under pressure, 7 = correction.",
    "Distribution days (this uptrend)": "Distribution days counted only since the current uptrend began.",
    "Above 50 DMA": "% of scanned stocks trading above their 50-day Daily Moving Average. Healthy markets have most stocks above it.",
    "Above 200 DMA": "% of scanned stocks trading above their 200-day Daily Moving Average.",
    "52-wk highs": "Stocks at a new 52-week (one-year) high today. More highs than lows is healthy.",
    "52-wk lows": "Stocks at a new 52-week (one-year) low today.",
    "Current condition": "The market's four-state condition: confirmed uptrend, uptrend under pressure, rally attempt, or correction.",
    "Since": "The date the current condition began (the day after the signal close).",
    "Data through": "The last trading day included in the calculation.",
    "RS rating": "RS (Relative Strength) rating 1-99. 80+ means the stock has outperformed most others.",
    "Acc/Dist grade": "Accumulation/Distribution grade A-E: buying versus selling pressure over 13 weeks. A is strongest.",
    "Off 52-wk high": "How far the price is below its highest price in the last year.",
    "Traded value": "Average money traded per day over 50 days (liquidity).",
    "Cash left in the sleeve": "Money still available to deploy inside the active sleeve after the cash buffer and current positions.",
    "Avg entry": "Average buy price across the three planned tranches.",
    "Hard stop": "The price where you sell no matter what, to cap the loss.",
    "Position": "Planned number of shares, and its value as a % of the active sleeve.",
    "Risk if stopped": "What you lose if the stop-loss is hit, in money.",
    "Long-term core": "The part of your portfolio for long-term investing (index funds and similar), kept apart from active trades.",
    "Deployable": "Active sleeve minus the cash buffer: the most you may invest in trades.",
    "Deployed": "Money currently invested in your open positions (at cost).",
    "Left to deploy": "Deployable money not yet invested.",
}

COLUMN_TIPS = {
    "RS": "RS (Relative Strength) rating 1-99. 80+ = market leaders.", "RS rating": "RS (Relative Strength) rating 1-99. 80+ = market leaders.",
    "rs_rating": "RS (Relative Strength) rating 1-99. 80+ = market leaders.",
    "acc_dist": "Accumulation/Distribution grade A-E. A = strong buying by big investors over 13 weeks.",
    "ret_3m": "Price change over the last 3 months (%).", "ret_6m": "Price change over the last 6 months (%).",
    "ret_12m": "Price change over the last 12 months (%).", "3M %": "Price change over the last 3 months.", "1D %": "Today's price change.",
    "chg_1d": "Today's price change (%).", "off_high": "% below the 52-week high.", "off high %": "% below the 52-week high.",
    "rs_line_high": "True when the stock's RS line (stock vs index) is at a 52-week high.",
    "turnover": "Average traded value per day (50 days) in Cr (India) or $M (US). Higher = easier to trade.",
    "pattern": "Base pattern detected: cup with handle, double bottom, flat base or VCP (Volatility Contraction Pattern).",
    "pivot": "The buy point: the high of the base. A breakout above it on strong volume is the trigger.",
    "pivot_dist": "% distance of price from the pivot. Positive = above it.", "vs pivot %": "% distance of price from the pivot. Positive = above it.",
    "Pivot": "The buy point: the high of the base.", "base_depth": "How far the base fell from its high to its low (%).",
    "rvol": "Relative volume: today's volume vs the 50-day average.", "rvol21": "Today's volume vs the 1-month average.",
    "Vol x 1M": "Today's volume divided by its 1-month average. 1.5x = 50% busier than usual.",
    "Vol x 50D": "Today's volume divided by its 50-day average.",
    "dry_days": "Days in the last 15 with volume under 60% of normal. Quiet trading before a breakout is a good sign.",
    "clv": "Close Location Value, -1 to +1: where the close sits in the day's range. +0.4 or more = closed near the high.",
    "CLV": "Close Location Value, -1 to +1: where the close sits in the day's range. +0.4 or more = closed near the high.",
    "entry_px": "Planned buy price.", "stop": "Stop-loss price: sell here to cap the loss.", "stop_pct": "Distance from entry down to the stop (%).",
    "qty": "Number of shares sized so a stop-out loses only your set risk.", "t2": "Target at 2x the risk (a 1:2 reward-to-risk).",
    "t3": "Target at 3x the risk (a 1:3 reward-to-risk).", "Mcap": "Market capitalisation: total value of the company. Cr (India) or $M (US).",
    "EPS YoY %": "EPS (Earnings Per Share) growth versus the same quarter last year (YoY = year on year).",
    "Sales YoY %": "Sales growth versus the same quarter last year.", "ROE %": "Return on Equity: profit earned on shareholders' money. 17%+ is strong.",
    "CANSLIM (Yahoo)": "PASS = every fundamental test passed on Yahoo data; PARTIAL = some data missing; FAIL = a test failed.",
    "trigger": "Breakout = closed above the prior 20-day high on strong volume. Absorption = very heavy volume with a strong close.",
    "gap %": "Size of the earnings gap-up.", "days since gap": "Trading days since the gap-up (PEAD = Post-Earnings Announcement Drift).",
    "order signal": "Why it is listed: a bulk or block deal, or an order-win headline.", "sessions listed": "Trading days since listing.",
    "under 1 year": "Demergers are usually under one year of trading history.", "volume ok": "Volume is above your minimum multiple.",
    "Catalysts": "The reasons the stock is listed: CANSLIM, PEAD, Big orders, Demerger.", "Status": "The Playbook verdict for this stock today.",
    "Playbook status": "ENTRY SIGNAL = trigger fired; SETUP = near its pivot; WATCH/AVOID = not ready.",
    "Above 50-DMA": "Price is above its 50-day Daily Moving Average.", "Risk cap %": "Highest risk per trade allowed in this market state.",
    "Dist. days (25)": "Distribution days in the last 25 sessions.", "Off 52-wk high %": "% below the 52-week high.",
    "news": "Number of news items mentioning the stock.", "reddit": "Number of Reddit posts mentioning the stock.",
    "sources": "How many different outlets mention it. More = broader coverage.", "sentiment": "Crude word-count mood of headlines, -1 (negative) to +1 (positive).",
    "order_win": "A headline says the company won or bagged an order.", "buzz": "Combined attention score: news + 2 x Reddit + number of sources.",
    "in_index": "False means the company is outside your scanned index.", "Market Trend": "The four-state market condition on that date.",
}

PAGE_ICON = {
    "Start Here": "👋", "Global Overview": "🌐", "Market Direction": "📊", "Market Direction History": "🕘",
    "Research Checklist": "🧭", "News & Buzz": "📰", "Research": "🔎", "RS Leaders": "🏆", "Industry Groups": "🏭",
    "CANSLIM Screen": "✅", "Base Patterns": "📐", "Watchlist": "⭐", "Stock Evaluation": "🔍", "Playbook": "🎯",
    "Positions": "💼", "Favorite Links": "🔗", "Saved Data": "💾", "Acronyms & Terms": "📖",
}

PAGE_INTRO = {
    "Start Here": "A two-minute guide to how this app works and what to do each day.",
    "Global Overview": "One screen for the health of the India and US markets. Green means conditions favour buying; anything else means research only.",
    "Market Direction": "The detailed view of one index: its trend, distribution days (heavy selling days) and breadth (how many stocks are rising).",
    "Market Direction History": "Every period the market spent in each of the four conditions, so you can see how long they last and compare with MarketSmith.",
    "Research Checklist": "What to do while the market is not in a confirmed uptrend: a short daily checklist, the rally-attempt tracker and your watch-list levels.",
    "News & Buzz": "Reads business news and Reddit to find which companies are in the headlines. News is a source of ideas, not buy signals.",
    "Research": "Filters the whole stock list for the setups that suit the market. In an uptrend: breakouts. Otherwise: defensive ideas to prepare.",
    "RS Leaders": "Stocks ranked by RS (Relative Strength): the ones that have risen more than most others. Leaders tend to lead the next advance.",
    "Industry Groups": "Which industries are strongest right now. Strong stocks usually sit in strong groups.",
    "CANSLIM Screen": "Tests stocks against the CANSLIM growth checklist: earnings and sales growth, return on equity, strong price trend and rising volume.",
    "Base Patterns": "Finds stocks forming tight price bases that often come before a breakout, with the buy point (pivot) and a suggested position size.",
    "Watchlist": "Your list of stocks to follow, with their latest price and distance from the buy point.",
    "Stock Evaluation": "Look up any single stock: price chart with moving averages and the index, our own strength ratings, company summary, financials, checklist, related stocks and news.",
    "Playbook": "The trading page (unlocked in a confirmed uptrend). Every candidate in one pool, then a full entry plan, stop-loss and exit rules.",
    "Positions": "Track what you own: money deployed, risk, and which exit rule has fired for each holding.",
    "Favorite Links": "Save the websites you use most, with a name and a note on what each is for, and open them in one click.",
    "Saved Data": "Back up or restore your watchlist, positions, saved research and market history.",
    "Acronyms & Terms": "Plain-English meaning of every acronym and term used in the app. Search by word.",
}

GLOSSARY = """Markets|NSE|National Stock Exchange of India|India's largest stock exchange.
Markets|BSE|Bombay Stock Exchange|India's oldest exchange. The Sensex is its main index.
Markets|NYSE|New York Stock Exchange|The largest US exchange by company value.
Markets|Nasdaq|National Association of Securities Dealers Automated Quotations|US exchange with many technology companies.
Markets|Nifty 50|National Stock Exchange Fifty|Index of 50 large NSE companies. The main gauge of the Indian market.
Markets|Sensex|Sensitive Index|BSE's index of 30 large companies.
Markets|S&P 500|Standard & Poor's 500|Index of 500 large US companies. The main gauge of the US market.
Markets|Dow Jones|Dow Jones Industrial Average|Index of 30 big US companies.
Markets|Index|Stock market index|A basket of stocks that measures how the market is doing.
Markets|Benchmark|Benchmark index|The index used to judge the market and compare stocks (Nifty 50 for India, S&P 500 for the US).
Markets|SME|Small and Medium Enterprises platform|Exchange segment for small companies. Thin trading, fixed lot sizes and tight price limits, so risk is higher.
Markets|EQ|Equity series|The normal trading series for mainboard stocks.
Markets|Mainboard|Main market|The main listing platform for larger, more liquid companies.
Markets|IPO|Initial Public Offering|A company's first sale of shares to the public.
Markets|ETF|Exchange-Traded Fund|A fund that trades like a stock, often tracking an index.
Markets|SIP|Systematic Investment Plan|Investing a fixed amount at regular intervals.
Markets|FII|Foreign Institutional Investor|Large overseas investors buying Indian shares.
Markets|FPI|Foreign Portfolio Investor|The current legal name for FIIs.
Markets|DII|Domestic Institutional Investor|Large Indian investors such as mutual funds and insurers.
Markets|Cr|Crore|10 million (1,00,00,000). Rs 5 Cr = Rs 50 lakh x 10.
Markets|Lakh|Lakh|100,000.
Markets|M / B|Million / Billion|1,000,000 / 1,000,000,000. Used for US amounts.
Markets|Market cap (Mcap)|Market capitalisation|Share price x number of shares: the total value of the company.
Markets|Circuit limit|Price band|The maximum a stock may rise or fall in a day. Small stocks hit it often.
Markets|Liquidity|Liquidity|How easily you can buy or sell without moving the price. Traded value is a measure.
Markets|Traded value (turnover)|Traded value|Average money traded per day. Low values mean poor liquidity.
Technical|SMA|Simple Moving Average|Average closing price over the last N days.
Technical|DMA|Daily Moving Average|Indian term for the average closing price over the last N days (50-DMA, 200-DMA).
Technical|EMA|Exponential Moving Average|A moving average that reacts faster to recent prices (21-EMA).
Technical|50-DMA / 200-DMA|50-day / 200-day Daily Moving Average|Medium-term and long-term trend lines. Price above both = healthy trend.
Technical|Volume|Trading volume|Number of shares traded in a day.
Technical|RVOL / Vol x|Relative Volume|Today's volume divided by normal volume. 1.5x = 50% busier than usual.
Technical|CLV|Close Location Value|Where the close sits in the day's range, from -1 (at the low) to +1 (at the high).
Technical|RS rating|Relative Strength rating|1-99 score: how a stock's recent gain compares with other stocks. 80+ = leaders.
Technical|RS line|Relative Strength line|Stock price divided by index price. Rising means the stock beats the market.
Technical|Acc/Dist grade|Accumulation/Distribution grade|A-E grade of buying versus selling pressure over 13 weeks.
Technical|Pivot|Pivot point / buy point|The high of a base. A breakout above it is the buy trigger.
Technical|Breakout|Breakout|Price closing above the pivot on strong volume.
Technical|Base|Base pattern|A period of sideways, tight trading that builds energy for the next move.
Technical|Cup with handle|Cup with handle|A base shaped like a teacup: a rounded dip, recovery, and a small pullback (the handle).
Technical|Flat base|Flat base|A tight sideways base, at most about 15% deep, lasting 5+ weeks.
Technical|Double bottom|Double bottom|A W-shaped base with two similar lows.
Technical|VCP|Volatility Contraction Pattern|A base where each pullback is smaller than the last, as selling dries up.
Technical|Volume dry-up|Volume dry-up|Days with volume well below normal: sellers have gone quiet.
Technical|Absorption|Absorption|Very heavy volume with a strong close: big buyers soaking up shares.
Technical|Climax|Climax candle|A sudden one-day jump over 12%, or a weak close on huge volume. Often a top, so entries are rejected.
Technical|Gap|Gap|A stock opening well above or below yesterday's close.
Technical|52-wk high / low|52-week high / low|The highest and lowest prices in the last year.
Technical|Support / Resistance|Support / Resistance|Price levels where a stock tends to stop falling or rising.
Market direction|Confirmed uptrend|Confirmed uptrend|A follow-through day has confirmed a new uptrend and selling is light. Trading mode.
Market direction|Uptrend under pressure|Uptrend under pressure|Selling is building; the uptrend may be tiring. Be very selective.
Market direction|Rally attempt|Rally attempt|After a correction low the index tries to recover. Wait for a follow-through day.
Market direction|Market in correction|Market in correction|Most stocks fall with the index. No new buys.
Market direction|Distribution day|Distribution day|An index day down 0.2%+ on higher volume than the day before: heavy selling by big investors.
Market direction|Follow-through day (FTD)|Follow-through day|A rally day of +1.25% or more on higher volume, from day 4 of a rally attempt. Confirms a new uptrend.
Market direction|Breadth|Market breadth|How many stocks are rising versus falling.
Fundamentals|EPS|Earnings Per Share|Company profit divided by number of shares.
Fundamentals|ROE|Return on Equity|Profit earned on shareholders' money. 17%+ is strong.
Fundamentals|QoQ|Quarter on Quarter|Compared with the previous quarter.
Fundamentals|YoY|Year on Year|Compared with the same period a year ago.
Fundamentals|CAGR|Compound Annual Growth Rate|Average yearly growth over several years.
Fundamentals|NP / PAT|Net Profit / Profit After Tax|What the company earns after all costs and tax.
Fundamentals|Sales|Revenue|Total money the company brings in from customers.
Technical|Peak volume|Peak volume|The biggest volume days; the chart prints their size (4.13M = 4.13 million shares).
Technical|Average volume line|Average volume line|The 50-day average of volume. Bars above it show unusual activity.
Technical|Log scale|Logarithmic scale|An axis where equal percentage changes take equal space.
Technical|OHLC bars|Open-High-Low-Close bars|A bar showing the day's open (left tick), high, low and close (right tick).
Methods|CANSLIM|Current earnings, Annual earnings, New highs, Supply and demand, Leader, Institutional sponsorship, Market direction|A seven-part checklist for growth stocks.
Methods|C|Current quarterly earnings|Latest quarter profit and sales growing fast (EPS +25%, sales +20% year on year here).
Methods|A|Annual earnings|Steady yearly profit growth and strong ROE.
Methods|N|New highs / new products|The price is near a 52-week high.
Methods|S|Supply and demand|Volume dries up in the base, then surges on the breakout.
Methods|L|Leader|A stock with a high RS rating in a strong industry.
Methods|I|Institutional sponsorship|Funds and big investors are buying (FII/DII holdings rising).
Methods|M|Market direction|The overall market must be in an uptrend.
Methods|PEAD|Post-Earnings Announcement Drift|Stocks with a big earnings surprise tend to keep drifting in that direction for weeks.
Methods|Demerger / Spin-off|Demerger / Spin-off|A company splits and one part lists separately. Early forced selling can create a bargain base.
Methods|Bulk deal|Bulk deal|A trade above 0.5% of a company's shares, reported by the exchange.
Methods|Block deal|Block deal|One large trade (about Rs 25 Cr or more) done in a special exchange window.
Methods|Delivery %|Delivery percentage|Share of traded shares actually taken for delivery. High = real buying, not day trading.
Methods|Order win|Order win|A company announcing a large new order. Often a catalyst.
Methods|Catalyst|Catalyst|The reason a stock may move.
Methods|Core-satellite|Core-satellite portfolio|A long-term core (index funds) plus a smaller active sleeve for stock picking.
Trading|Stop-loss|Stop-loss|The price at which you sell to limit a loss.
Trading|Hard stop|Hard stop|A fixed stop-loss you always honour (7.5-10% below entry here).
Trading|Trailing stop|Trailing stop|A stop that moves up behind the price as the trade works.
Trading|Risk per trade|Risk per trade|The most you lose on one trade, as a % of total equity.
Trading|Position size|Position size|Shares to buy so a stop-out loses only your chosen risk.
Trading|Tranche|Tranche|One part of a staged entry (40% / 35% / 25% here).
Trading|Breakeven|Breakeven|Your entry price: a stop here means no loss.
Trading|R:R|Risk-to-reward ratio|Potential gain compared with potential loss. 1:2 = gain twice the risk.
Trading|Slippage|Slippage|The gap between the price you expected and the price you got.
Trading|Watchlist|Watchlist|Stocks you follow and prepare to act on later.
Trading|Paper trading|Paper trading|Practising with pretend money before using real money.
Trading|Backtest|Backtest|Testing a rule on past data to see how it would have done.
App terms|Trading mode|Trading mode|Market is in a confirmed uptrend: new trades are allowed.
App terms|Research mode|Research mode|Market is not in a confirmed uptrend: no new trades; prepare and watch.
App terms|Risk cap|Risk cap|The highest risk per trade allowed in the current market state.
App terms|Playbook|Playbook|The app's rule set for entries, sizing and exits.
App terms|Pool|Candidate pool|All stocks from the four catalysts in one table.
App terms|Universe|Stock universe|The list of stocks the app scans (for example Nifty 500).
App terms|Sleeve|Active sleeve|Part of your money used for active stock picking.
App terms|Regime|Market regime|The market's overall state (uptrend, pressure, correction).
"""


def glossary_rows():
    rows = []
    for line in GLOSSARY.strip().splitlines():
        parts = line.split("|")
        if len(parts) == 4:
            rows.append(dict(zip(["Category", "Term", "Full form", "Plain meaning"], parts)))
    return rows


def _tip_for(label):
    if not isinstance(label, str):
        return None
    if label in TIPS:
        return TIPS[label]
    best = max((k for k in TIPS if label.startswith(k)), key=len, default=None)
    return TIPS[best] if best else None


def install_tooltips(st):
    """Adds a plain-language tooltip to every widget whose label is in TIPS and has no help text."""
    if getattr(st, "_lab_tips_installed", False):
        return
    from streamlit.delta_generator import DeltaGenerator as DG

    def wrap(orig):
        @functools.wraps(orig)
        def inner(self, label, *a, **k):
            if k.get("help") is None:
                tip = _tip_for(label)
                if tip:
                    k["help"] = tip
            return orig(self, label, *a, **k)
        return inner
    for name in ("slider", "number_input", "selectbox", "multiselect", "checkbox", "radio", "text_input",
                 "text_area", "file_uploader", "metric"):
        if hasattr(DG, name):
            setattr(DG, name, wrap(getattr(DG, name)))
            if hasattr(st, name):
                setattr(st, name, getattr(st._main, name))
    st._lab_tips_installed = True
