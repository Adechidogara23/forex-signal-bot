import os, time, requests, pandas as pd
from datetime import datetime, timezone, timedelta
from requests.exceptions import RequestException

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

def send_telegram(msg, max_retries=3, delay=2):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    for attempt in range(max_retries):
        try:
            r = requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": msg}, timeout=10)
            print("Telegram HTTP status:", r.status_code)
            return r
        except RequestException as e:
            print(f"Telegram attempt {attempt+1} failed: {e}")
            if attempt < max_retries - 1:
                time.sleep(delay)
    print("Telegram message failed after retries.")
    return None

def fetch_1m(symbol, max_retries=3, delay=2):
    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": symbol,
        "interval": "1min",
        "outputsize": 60,
        "apikey": TWELVE_DATA_KEY
    }
    for attempt in range(max_retries):
        try:
            r = requests.get(url, params=params, timeout=15).json()
            if "values" not in r:
                print(f"API error {symbol}: {r}")
                return None
            df = pd.DataFrame(r["values"])
            for c in ["open", "high", "low", "close"]:
                df[c] = pd.to_numeric(df[c])
            return df.iloc[::-1].reset_index(drop=True)
        except RequestException as e:
            print(f"API attempt {attempt+1} failed for {symbol}: {e}")
            if attempt < max_retries - 1:
                time.sleep(delay)
    print(f"API failed for {symbol} after retries.")
    return None

# ... keep compute_signal() unchanged ...

def main():
    n = now_wat()
    print("Bot started at", n.strftime("%Y-%m-%d %H:%M WAT"))

    if n.weekday() >= 5:
        print("Weekend. Exiting.")
        return

    if n.hour == 12 and n.minute >= 45:
        while now_wat().hour < 13:
            print("Waiting for 13:00 WAT...")
            time.sleep(30)

    if not in_trading_window():
        print("Outside trading window. Exiting.")
        return

    send_telegram(
        "🟢 Bot is active (PREPARE MODE: 2-min early alert):\n"
        "• EUR/USD\n• GBP/USD\n• AUD/USD\n"
        f"Window: 13:00–17:00 WAT\nTime: {now_wat().strftime('%H:%M WAT')}"
    )

    last_alerts = {}
    signals_sent = 0

    while in_trading_window():
        try:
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

                    detected_at = now_wat()
                    entry_time = (detected_at + timedelta(minutes=2)).replace(second=0, microsecond=0)
                    price = df.iloc[-1]["close"]

                    msg = (
                        f"🔔 PREPARE: {name} {signal}\n"
                        f"Detected: {detected_at.strftime('%H:%M WAT')}\n"
                        f"⏰ ENTER AT: {entry_time.strftime('%H:%M:00 WAT')}\n"
                        f"Signal price: {price:.5f}\n"
                        f"Confidence: {conf}%\n"
                        f"Recommended expiry: 5M\n"
                        f"Risk: max $1 stake"
                    )
                    send_telegram(msg)
                    last_alerts[name] = (signal, now_wat())
                    signals_sent += 1

            print("Sleeping 60 seconds...")
            time.sleep(60)
        except Exception as e:
            print("Unexpected error in loop:", e)
            time.sleep(30)

    send_telegram(f"🔴 Session ended. Signals sent: {signals_sent}")
    print("Trading window closed. Exiting.")

if __name__ == "__main__":
    main()
