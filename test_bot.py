import unittest
import bot


def candles(closes, spread=1.0):
    """Свечи с high = close + spread и low = close - spread."""
    return [
        {"date": f"2026-11-{i + 1:02d}", "high": c + spread, "low": c - spread, "close": c}
        for i, c in enumerate(closes)
    ]


FLAT = [100.0] * 20  # 20 дней: high 101, low 99


class EntryRule(unittest.TestCase):
    def test_close_above_20_day_high_enters(self):
        self.assertTrue(bot.entry_signal(candles(FLAT + [102])))

    def test_close_equal_to_high_does_not_enter(self):
        self.assertFalse(bot.entry_signal(candles(FLAT + [101])))

    def test_close_below_high_does_not_enter(self):
        self.assertFalse(bot.entry_signal(candles(FLAT + [100.5])))

    def test_only_last_20_days_count(self):
        # Пик 21 день назад в расчёт не входит.
        self.assertTrue(bot.entry_signal(candles([500] + FLAT + [102])))
        # Пик 20 дней назад входит.
        self.assertFalse(bot.entry_signal(candles([500] + FLAT[1:] + [102])))

    def test_not_enough_history(self):
        self.assertFalse(bot.entry_signal(candles([100] * 10 + [200])))


class ExitRule(unittest.TestCase):
    def test_close_below_10_day_low_exits(self):
        self.assertTrue(bot.exit_signal(candles(FLAT + [98])))

    def test_close_equal_to_low_does_not_exit(self):
        self.assertFalse(bot.exit_signal(candles(FLAT + [99])))

    def test_only_last_10_days_count(self):
        # Провал 11 дней назад в расчёт не входит.
        self.assertTrue(bot.exit_signal(candles([10] + [100] * 10 + [98])))
        # Провал 10 дней назад входит.
        self.assertFalse(bot.exit_signal(candles([10] + [100] * 9 + [98])))

    def test_exit_levels(self):
        c = candles([100] * 10 + [90])
        self.assertEqual(bot.broken_exit_level(c), 99)  # минимум 10 дней до сегодня
        self.assertEqual(bot.next_exit_level(c), 89)    # с учётом сегодняшней свечи


class Process(unittest.TestCase):
    def test_buy_now_opens_position(self):
        state = {"positions": {}}
        text = bot.process(state, {"BTCUSDT": candles(FLAT + [105])})
        self.assertEqual(state["positions"]["BTCUSDT"]["entry_price"], 105)
        self.assertIn("BTC — 🟢 КУПИТЬ СЕЙЧАС", text)
        self.assertIn("Цена 105.00", text)
        self.assertIn("Продать, если закроется ниже 99.00", text)

    def test_hold_shows_purchase_and_sell_level(self):
        state = {"positions": {"BTCUSDT": {"entry_price": 90, "entry_date": "2026-12-01"}}}
        text = bot.process(state, {"BTCUSDT": candles(FLAT + [105])})
        self.assertEqual(state["positions"]["BTCUSDT"]["entry_price"], 90)
        self.assertIn("BTC — ✅ ДЕРЖАТЬ", text)
        self.assertIn("Куплено 01.12.2026 по 90.00", text)
        self.assertIn("Продать, если закроется ниже 99.00", text)

    def test_sell_now_closes_position(self):
        state = {"positions": {"ETHUSDT": {"entry_price": 80, "entry_date": "2026-12-01"}}}
        text = bot.process(state, {"ETHUSDT": candles(FLAT + [96])})
        self.assertEqual(state["positions"], {})
        self.assertIn("ETH — 🔴 ПРОДАТЬ СЕЙЧАС", text)
        self.assertIn("закрылась ниже 99.00", text)
        self.assertIn("+20.0%", text)

    def test_wait_shows_buy_level_and_distance(self):
        state = {"positions": {}}
        text = bot.process(state, {"SOLUSDT": candles(FLAT[:-1] + [90.9])})
        self.assertEqual(state["positions"], {})
        self.assertIn("SOL — ⏳ ЖДАТЬ", text)
        self.assertIn("Купить, если закроется выше 101.00", text)
        self.assertIn("Сейчас 90.90, до уровня 11.1%", text)

    def test_one_message_for_all_coins_with_footer(self):
        market = {"BTCUSDT": candles(FLAT + [105]), "ETHUSDT": candles(FLAT + [100])}
        text = bot.process({"positions": {}}, market)
        self.assertIn("BTC — 🟢", text)
        self.assertIn("ETH — ⏳", text)
        self.assertTrue(text.endswith("Действовать: сегодня, спот, без плеча"))


if __name__ == "__main__":
    unittest.main()
