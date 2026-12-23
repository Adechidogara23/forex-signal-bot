import os, requests, pandas as pd
from datetime import datetime, timezone, timedelta

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
TWELVE_DATA_KEY = os.environ["TWELVE_DATA_KEY"]

# True = test mode (runs now outside 13:00-17:00 WAT). Set to False after testing.
TEST_MODE = True

PAIRS = {
    "EUR/USD": "EUR/USD",
    "GBP/USD": "GBP/USD",
    "AUD/USD": "AUD/USD"
}

WAT = timezone(timedelta(hours=1))

def in_trading_window():
    now = datetime.now(WAT)
    return now.weekday() < 5 and 13 <= now.hour < 17

def send_telegram(msg):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=10)
    print("Telegram HTTP status:", r.status_code)
    print("Telegram response:", r.text)

def fetch_1m(symbol):
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": "1min",
        "outputsize": 60,
        "apikey": TWELVE_DATA_KEY
    }
    r = requests.get(url, params=params, timeout=15).json()
    print(f"API {symbol}: status={r.get('status')}, code={r.get('code')}, message={r.get('message')}, values={len(r.get('values', []))}")
    if "values" not in r:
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
    last = df.iloc[-1]
    prev = df.iloc[-2]

    vol_ok = last["atr"] > df["atr"].rolling(30).mean().iloc[-1]
    if not vol_ok:
        return "NO TRADE", 50

    if last["ema8"] > last["ema21"] and prev["ema8"] <= prev["ema21"] and 45 < last["rsi"] < 70:
        return "BUY", 62
    if last["ema8"] < last["ema21"] and prev["ema8"] >= prev["ema21"] and 30 < last["rsi"] < 55:
        return "SELL", 62
    return "NO TRADE", 50

def main():
    print("Bot started. TEST_MODE =", TEST_MODE)
    print("Chat ID length:", len(TELEGRAM_CHAT_ID), "Token length:", len(TELEGRAM_TOKEN))

    send_telegram("✅ Test message: Telegram connected!")

    if TEST_MODE:
        for name, sym in PAIRS.items():
            df = fetch_1m(sym)
            if df is not None and len(df) >= 40:
                signal, conf = compute_signal(df)
                print(f"Test {name}: signal={signal}, conf={conf}, last_close={df.iloc[-1]['close']}")
        return

    if not in_trading_window():
        print("Outside trading window. Exiting.")
        return

    for name, sym in PAIRS.items():
        df = fetch_1m(sym)
        if df is None or len(df) < 40:
            continue

        signal, conf = compute_signal(df)
        if signal != "NO TRADE":
            price = df.iloc[-1]["close"]
            msg = (
                f"📊 {name} {signal}\n"
                f"Price: {price:.5f}\n"
                f"Confidence: {conf}%\n"
                f"Expiry: 1M–3M\n"
                f"Risk: max $1 stake\n"
                f"Time: {datetime.now(WAT).strftime('%H:%M WAT')}"
            )
            send_telegram(msg)

if __name__ == "__main__":
    main()
