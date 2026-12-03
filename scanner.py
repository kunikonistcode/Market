import os
import requests
import pandas as pd
import yfinance as yf
from datetime import datetime
import pytz

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# Watchlist: (Symbol, ORB Candles Count: 1=15m, 2=30m)
WATCHLIST = [
    ("RVNL.NS", 1),
    ("NBCC.NS", 1),
    ("MAZDOCK.NS", 1),
    ("TATASTEEL.NS", 2),
    ("HUDCO.NS", 2),
]

LEVERAGE = 5
COST_PCT = 0.0009  # 0.04% Flattrade charges + 0.05% slippage
IST = pytz.timezone("Asia/Kolkata")
now = datetime.now(IST)
today_str = now.strftime("%Y-%m-%d")

def send_telegram(msg):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": CHAT_ID, "text": msg, "parse_mode": "Markdown"})

def simulate_day_orb(day_df, candles):
    if len(day_df) < candles + 2:
        return None
    or_h = float(day_df.iloc[:candles]["High"].max())
    or_l = float(day_df.iloc[:candles]["Low"].min())
    rng = or_h - or_l
    if rng <= 0:
        return None

    pos, entry = 0, 0.0
    pnl_pct = None
    for i in range(candles, len(day_df) - 1):
        r = day_df.iloc[i]
        if pos == 0:
            if r["High"] > or_h: pos, entry = 1, or_h
            elif r["Low"] < or_l: pos, entry = -1, or_l
        elif pos == 1:
            if r["Low"] <= or_l:
                pnl_pct = (or_l - entry) / entry; pos = 0; break
            elif r["High"] >= entry + 1.5 * rng:
                pnl_pct = (1.5 * rng) / entry; pos = 0; break
        elif pos == -1:
            if r["High"] >= or_h:
                pnl_pct = (entry - or_h) / entry; pos = 0; break
            elif r["Low"] <= entry - 1.5 * rng:
                pnl_pct = (1.5 * rng) / entry; pos = 0; break

    if pos != 0:
        pnl_pct = ((float(day_df.iloc[-1]["Close"]) - entry) / entry) * pos

    if pnl_pct is None:
        return 0.0
    return round((pnl_pct - COST_PCT) * LEVERAGE * 100, 2)

# Market hours check (Mon-Fri, 9:15 AM to 3:30 PM IST)
is_manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
if not is_manual and (now.weekday() >= 5 or not (9 <= now.hour <= 15)):
    print("Market closed.")
    exit()

daily_summary = []
last_3d_report = []
alerts = []

for sym, candles in WATCHLIST:
    df = yf.download(sym, period="7d", interval="15m", progress=False)
    if df is None or df.empty:
        continue
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.index = df.index.tz_convert(IST)
    df["date_str"] = df.index.strftime("%Y-%m-%d")
    name = sym.replace(".NS", "")
    tf_label = "15m" if candles == 1 else "30m"

    # 1. Last 3 Working Days Performance
    past_dates = sorted([d for d in df["date_str"].unique() if d < today_str])[-3:]
    day_results = []
    for d in past_dates:
        res = simulate_day_orb(df[df["date_str"] == d], candles)
        if res is not None:
            icon = "✅" if res > 0 else ("❌" if res < 0 else "➖")
            day_results.append(f"{icon}{res:+.1f}%")
    if day_results:
        last_3d_report.append(f"• *{name}* ({tf_label}): " + " | ".join(day_results))

    # 2. Today's Levels & Live Breakout Check
    today_df = df[df["date_str"] == today_str]
    if len(today_df) < candles:
        continue

    or_df = today_df.iloc[:candles]
    or_high = round(float(or_df["High"].max()), 2)
    or_low = round(float(or_df["Low"].min()), 2)
    rng = round(or_high - or_low, 2)
    last_close = round(float(today_df.iloc[-1]["Close"]), 2)

    daily_summary.append(f"• *{name}* ({tf_label}): High `{or_high}` | Low `{or_low}` | CMP `{last_close}`")

    if last_close > or_high:
        target = round(or_high + 1.5 * rng, 2)
        alerts.append(f"🟢 *BUY {name}* ({tf_label} ORB)\nEntry: `{or_high}` | Target: `{target}` | SL: `{or_low}`")
    elif last_close < or_low:
        target = round(or_low - 1.5 * rng, 2)
        alerts.append(f"🔴 *SELL {name}* ({tf_label} ORB)\nEntry: `{or_low}` | Target: `{target}` | SL: `{or_high}`")

# Morning Summary + Last 3 Days Report (9:30-9:50 AM IST ya Manual Run par)
if (now.hour == 9 and 30 <= now.minute <= 50) or is_manual:
    msg = f"📊 *NSE ORB Daily Report ({today_str})*\n\n"
    if last_3d_report:
        msg += "*Last 3 Working Days (5x Net%):*\n" + "\n".join(last_3d_report) + "\n\n"
    if daily_summary:
        msg += "*Today's Levels:*\n" + "\n".join(daily_summary)
    else:
        msg += "_Today's market data not open yet._"
    send_telegram(msg)

# Live Breakout Alerts
if alerts:
    send_telegram("🚨 *NSE BREAKOUT ALERTS*\n\n" + "\n\n".join(alerts))