"""Бот «Черепаха».

Покупка: дневная свеча закрылась выше максимума 20 предыдущих дней.
Продажа: дневная свеча закрылась ниже минимума 10 предыдущих дней.
Раз в день бот шлёт в Telegram одно сообщение со статусом каждой монеты.
Открытые позиции хранятся в state.json.
"""
import copy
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
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
ENV_FILE = os.path.join(HERE, ".env")  # TELEGRAM_TOKEN и TELEGRAM_CHAT_ID, в git не попадает
LOG_FILE = os.path.join(HERE, "bot.log")
# Публичное зеркало рыночных данных Binance: без ключей и без региональных блокировок.
KLINES_URL = "https://data-api.binance.vision/api/v3/klines"
FOOTER = "Действовать: сегодня, спот, без плеча"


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
    """Уровень продажи на завтра: минимум последних 10 дней, включая сегодня."""
    return min(c["low"] for c in candles[-EXIT_DAYS:])


def next_entry_level(candles):
    """Уровень покупки на завтра: максимум последних 20 дней, включая сегодня."""
    return max(c["high"] for c in candles[-ENTRY_DAYS:])


# ---------- Сообщение ----------

def coin(symbol):
    return symbol.removesuffix("USDT")


def fmt(price):
    return f"{price:,.2f}".replace(",", " ")


def ru_date(iso_date):
    y, m, d = iso_date.split("-")
    return f"{d}.{m}.{y}"


def coin_status(symbol, candles, positions):
    """Статус одной монеты. Меняет positions при покупке и продаже."""
    close = candles[-1]["close"]
    pos = positions.get(symbol)

    if pos and exit_signal(candles):
        del positions[symbol]
        return (
            "🔴 ПРОДАТЬ СЕЙЧАС\n"
            f"Цена {fmt(close)}, закрылась ниже {fmt(broken_exit_level(candles))}\n"
            f"Итог: {(close / pos['entry_price'] - 1) * 100:+.1f}% от покупки по {fmt(pos['entry_price'])}"
        )
    if pos:
        return (
            "✅ ДЕРЖАТЬ\n"
            f"Куплено {ru_date(pos['entry_date'])} по {fmt(pos['entry_price'])}\n"
            f"Продать, если закроется ниже {fmt(next_exit_level(candles))}"
        )
    if entry_signal(candles):
        positions[symbol] = {"entry_price": close, "entry_date": candles[-1]["date"]}
        return (
            "🟢 КУПИТЬ СЕЙЧАС\n"
            f"Цена {fmt(close)}\n"
            f"Продать, если закроется ниже {fmt(next_exit_level(candles))}"
        )
    level = next_entry_level(candles)
    return (
        "⏳ ЖДАТЬ\n"
        f"Купить, если закроется выше {fmt(level)}\n"
        f"Сейчас {fmt(close)}, до уровня {(level / close - 1) * 100:.1f}%"
    )


def process(state, market):
    """Применяет правила ко всем монетам, меняет state и возвращает текст сообщения.

    market: {symbol: [закрытые дневные свечи, старые в начале]}
    """
    positions = state.setdefault("positions", {})
    day = next(iter(market.values()))[-1]["date"]
    blocks = [f"{coin(s)} — {coin_status(s, c, positions)}" for s, c in market.items()]
    return f"🐢 Черепаха, итоги дня {ru_date(day)}\n\n" + "\n\n".join(blocks) + f"\n\n{FOOTER}"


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


def fetch_market(attempts=10, pause=30):
    """Свечи всех монет. Если сети пока нет (компьютер только проснулся), ждёт до ~5 минут."""
    for attempt in range(1, attempts + 1):
        try:
            return {s: fetch_closed_candles(s, int(time.time() * 1000)) for s in SYMBOLS}
        except OSError as e:
            if attempt == attempts:
                raise
            log(f"Нет связи с Binance ({e}), попытка {attempt}/{attempts}, жду {pause} с")
            time.sleep(pause)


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


def load_env():
    """Читает KEY=VALUE из .env в переменные окружения."""
    if not os.path.exists(ENV_FILE):
        return
    with open(ENV_FILE, encoding="utf-8-sig") as f:
        for line in f:
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip('"'))


def log(text):
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  {text}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def main():
    load_env()
    try:
        run()
    except Exception as e:
        log(f"ОШИБКА: {e!r}")
        try:
            send_telegram(
                "⚠️ Черепаха: запуск не удался, сегодняшнего статуса нет.\n"
                f"Ошибка: {e}\nПодробности в файле bot.log на компьютере."
            )
        except Exception as e2:
            log(f"Не удалось отправить уведомление о сбое: {e2!r}")
        sys.exit(1)


def run():
    if "--test-fail" in sys.argv:
        raise RuntimeError("проверка уведомления о сбое, всё в порядке")

    market = fetch_market()
    state = load_state()

    if "--test" in sys.argv:
        # Тот же расчёт, но на копии: state.json не меняется.
        text = process(copy.deepcopy(state), market)
        send_telegram("🧪 ТЕСТ — позиции не меняются\n\n" + text)
        log("Тестовое сообщение отправлено")
        return

    last_candle = market[SYMBOLS[0]][-1]["date"]
    if state.get("last_candle") == last_candle:
        log(f"Свеча {last_candle} уже обработана, ничего не делаю")
        return

    send_telegram(process(state, market))
    state["last_candle"] = last_candle
    save_state(state)
    log(f"Обработана свеча {last_candle}, позиции: {list(state['positions']) or 'нет'}")


if __name__ == "__main__":
    main()
