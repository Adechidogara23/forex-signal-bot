import os, time, requests, pandas as pd
from datetime import datetime, timezone, timedelta

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TWELVE_DATA_KEY = os.environ["TWELVE_DATA_KEY"]

PAIRS = {
    "EUR/USD": "EUR/USD",
    "GBP/USD": "GBP/USD",
    "AUD/USD": "AUD/USD"
}

WAT = timezone(timedelta(hours=1))

def now_wat():
    return datetime.now(WAT)

def in_trading_window():
    n = now_wat()
    return n.weekday() < 5 and 13 <= n.hour < 17

def send_telegram(msg):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=10)
    print("Telegram HTTP status:", r.status_code)

def fetch_1m(symbol):
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": "1min",
        "outputsize": 60,
        "apikey": TWELVE_DATA_KEY
    }
    r = requests.get(url, params=params, timeout=15).json()
    if "values" not in r:
        print(f"API error {symbol}: {r}")
        return None
    df = pd.DataFrame(r["values"])
    for c in ["open", "high", "low", "close"]:
        df[c] = pd.to_numeric(df[c])
    return df.iloc[::-1].reset_index(drop=True)

def compute_signal(df):
    df = df.copy()
    df["ema8"] = df["close"].ewm(span=8).mean()
    df["ema21"] = df["close"].ewm(span=21).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    df["rsi"] = 100 - (100 / (1 + gain / (loss + 1e-9)))
    df["atr"] = (df["high"] - df["low"]).rolling(14).mean()

    df["cross_up"] = (df["ema8"] > df["ema21"]) & (df["ema8"].shift(1) <= df["ema21"].shift(1))
    df["cross_down"] = (df["ema8"] < df["ema21"]) & (df["ema8"].shift(1) >= df["ema21"].shift(1))

    last = df.iloc[-1]
    prev = df.iloc[-2]

    atr_ma = df["atr"].rolling(30).mean().iloc[-1]
    vol_ok = pd.notna(last["atr"]) and pd.notna(atr_ma) and last["atr"] >= atr_ma * 0.6
    if not vol_ok:
        return "NO TRADE", 45

    recent_up = df["cross_up"].iloc[-3:].any()
    recent_down = df["cross_down"].iloc[-3:].any()

    # BUY: crossover in last 3 candles OR steady upward momentum
    buy_momentum = (
        last["ema8"] > last["ema21"]
        and last["close"] > last["ema8"]
        and prev["close"] > prev["ema8"]
    )
    if (recent_up or buy_momentum) and 45 <= last["rsi"] <= 72:
        return "BUY", 65

    # SELL: crossover in last 3 candles OR steady downward momentum
    sell_momentum = (
        last["ema8"] < last["ema21"]
        and last["close"] < last["ema8"]
        and prev["close"] < prev["ema8"]
    )
    if (recent_down or sell_momentum) and 28 <= last["rsi"] <= 55:
        return "SELL", 65

    return "NO TRADE", 50

def main():
    n = now_wat()
    print("Bot started at", n.strftime("%Y-%m-%d %H:%M WAT"))

    if n.weekday() >= 5:
        print("Weekend. Exiting.")
        return

    # If started around 12:45-12:59 WAT, wait for 13:00 WAT
    if n.hour == 12 and n.minute >= 45:
        while now_wat().hour < 13:
            print("Waiting for 13:00 WAT...")
            time.sleep(60)

    if not in_trading_window():
        print("Outside trading window. Exiting.")
        return

    send_telegram(
        "🟢 Bot is active and monitoring:\n"
        "• EUR/USD\n• GBP/USD\n• AUD/USD\n"
        f"Window: 13:00–17:00 WAT\nTime: {now_wat().strftime('%H:%M WAT')}"
    )

    last_alerts = {}
    signals_sent = 0

    while in_trading_window():
        for name, sym in PAIRS.items():
            df = fetch_1m(sym)
            if df is None or len(df) < 40:
                continue

            signal, conf = compute_signal(df)
            print(f"{name}: {signal} ({conf}%)")

            if signal != "NO TRADE":
                prev_alert = last_alerts.get(name)
                if prev_alert and prev_alert[0] == signal and (now_wat() - prev_alert[1]).total_seconds() < 900:
                    continue

                price = df.iloc[-1]["close"]
                msg = (
                    f"📊 {name} {signal}\n"
                    f"Price: {price:.5f}\n"
                    f"Confidence: {conf}%\n"
                    f"Expiry: 1M–3M\n"
                    f"Risk: max $1 stake\n"
                    f"Time: {now_wat().strftime('%H:%M WAT')}"
                )
                send_telegram(msg)
                last_alerts[name] = (signal, now_wat())
                signals_sent += 1

        print("Sleeping 5 minutes...")
        time.sleep(300)

    send_telegram(f"🔴 Session ended at 17:00 WAT. Signals sent: {signals_sent}")
    print("Trading window closed. Exiting.")

if __name__ == "__main__":
    main()
