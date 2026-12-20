"""Бот «Черепаха».

Вход: дневная свеча закрылась выше максимума 20 предыдущих дней.
Выход: дневная свеча закрылась ниже минимума 10 предыдущих дней.
Сигналы уходят в Telegram, открытые позиции хранятся в state.json.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
ENTRY_DAYS = 20
EXIT_DAYS = 10
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
# Публичное зеркало рыночных данных Binance: без ключей и без гео-блокировки
# (api.binance.com отвечает 451 на серверах GitHub Actions в США).
KLINES_URL = "https://data-api.binance.vision/api/v3/klines"


# ---------- Правила ----------

def entry_signal(candles):
    """Закрытие последней свечи выше максимума 20 предыдущих дней."""
    if len(candles) < ENTRY_DAYS + 1:
        return False
    return candles[-1]["close"] > max(c["high"] for c in candles[-ENTRY_DAYS - 1:-1])


def exit_signal(candles):
    """Закрытие последней свечи ниже минимума 10 предыдущих дней."""
    if len(candles) < EXIT_DAYS + 1:
        return False
    return candles[-1]["close"] < min(c["low"] for c in candles[-EXIT_DAYS - 1:-1])


def broken_exit_level(candles):
    """Уровень, который проверялся сегодня: минимум 10 предыдущих дней."""
    return min(c["low"] for c in candles[-EXIT_DAYS - 1:-1])


def next_exit_level(candles):
    """Уровень выхода на завтра: минимум последних 10 дней, включая сегодня."""
    return min(c["low"] for c in candles[-EXIT_DAYS:])


# ---------- Логика дня ----------

def coin(symbol):
    return symbol.removesuffix("USDT")


def fmt(price):
    return f"{price:,.2f}".replace(",", " ")


def process(state, market, today):
    """Применяет правила ко всем монетам, меняет state, возвращает сообщения.

    market: {symbol: [закрытые дневные свечи, старые в начале]}
    today: дата запуска (UTC), нужна для воскресной сводки.
    """
    positions = state.setdefault("positions", {})
    messages = []
    for symbol, candles in market.items():
        close = candles[-1]["close"]
        if symbol in positions:
            if exit_signal(candles):
                entry = positions.pop(symbol)["entry_price"]
                messages.append(
                    f"🐢 {coin(symbol)}: ВЫХОД\n"
                    f"Цена: {fmt(close)}\n"
                    f"Уровень выхода: {fmt(broken_exit_level(candles))} (пробит)\n"
                    f"Результат: {(close / entry - 1) * 100:+.1f}% от входа {fmt(entry)}"
                )
        elif entry_signal(candles):
            positions[symbol] = {"entry_price": close, "entry_date": candles[-1]["date"]}
            messages.append(
                f"🐢 {coin(symbol)}: ВХОД\n"
                f"Цена: {fmt(close)}\n"
                f"Уровень выхода: {fmt(next_exit_level(candles))}"
            )

    if today.weekday() == 6:  # воскресенье
        messages.append(weekly_summary(positions, market))
    return messages


def weekly_summary(positions, market):
    if not positions:
        return "🐢 Сводка за неделю: открытых позиций нет."
    lines = ["🐢 Сводка за неделю, открытые позиции:"]
    for symbol, pos in positions.items():
        candles = market[symbol]
        close = candles[-1]["close"]
        lines.append(
            f"\n{coin(symbol)}: вход {fmt(pos['entry_price'])} ({pos['entry_date']}), "
            f"сейчас {fmt(close)} ({(close / pos['entry_price'] - 1) * 100:+.1f}%), "
            f"выход {fmt(next_exit_level(candles))}"
        )
    return "\n".join(lines)


# ---------- Ввод-вывод ----------

def fetch_closed_candles(symbol, now_ms):
    query = urllib.parse.urlencode({"symbol": symbol, "interval": "1d", "limit": ENTRY_DAYS + 5})
    with urllib.request.urlopen(f"{KLINES_URL}?{query}", timeout=30) as resp:
        rows = json.load(resp)
    return [
        {
            "date": datetime.fromtimestamp(r[0] / 1000, timezone.utc).strftime("%Y-%m-%d"),
            "high": float(r[2]),
            "low": float(r[3]),
            "close": float(r[4]),
        }
        for r in rows
        if r[6] < now_ms  # отбрасываем текущую, ещё не закрытую свечу
    ]


def send_telegram(text):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("[нет TELEGRAM_TOKEN/TELEGRAM_CHAT_ID, сообщение не отправлено]\n" + text + "\n")
        return
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    with urllib.request.urlopen(url, data=data, timeout=30) as resp:
        if not json.load(resp).get("ok"):
            raise RuntimeError("Telegram не принял сообщение")


def load_state():
    if not os.path.exists(STATE_FILE):
        return {"last_candle": None, "positions": {}}
    with open(STATE_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    now = datetime.now(timezone.utc)
    market = {s: fetch_closed_candles(s, int(time.time() * 1000)) for s in SYMBOLS}
    state = load_state()

    if "--test" in sys.argv:
        lines = ["🐢 Тестовое сообщение: бот «Черепаха» на связи.", ""]
        for symbol, candles in market.items():
            lines.append(
                f"{coin(symbol)}: закрытие {fmt(candles[-1]['close'])}, "
                f"вход выше {fmt(max(c['high'] for c in candles[-ENTRY_DAYS:]))}, "
                f"выход ниже {fmt(next_exit_level(candles))}"
            )
        open_coins = ", ".join(coin(s) for s in state.get("positions", {})) or "нет"
        lines.append(f"\nОткрытые позиции: {open_coins}")
        send_telegram("\n".join(lines))
        return

    last_candle = market[SYMBOLS[0]][-1]["date"]
    if state.get("last_candle") == last_candle:
        print(f"Свеча {last_candle} уже обработана, выходим.")
        return

    for text in process(state, market, now.date()):
        send_telegram(text)
    state["last_candle"] = last_candle
    save_state(state)
    print(f"Обработана свеча {last_candle}. Позиции: {list(state['positions'])}")


if __name__ == "__main__":
    main()
