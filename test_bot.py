import unittest
from datetime import date

import bot


def candles(closes, spread=1.0):
    """Свечи с high = close + spread и low = close - spread."""
    return [
        {"date": f"d{i}", "high": c + spread, "low": c - spread, "close": c}
        for i, c in enumerate(closes)
    ]


FLAT = [100.0] * 20  # 20 дней: high 101, low 99
SATURDAY = date(2026, 12, 19)
SUNDAY = date(2026, 12, 20)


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
    def test_entry_opens_position_and_reports(self):
        state = {"positions": {}}
        msgs = bot.process(state, {"BTCUSDT": candles(FLAT + [105])}, SATURDAY)
        self.assertEqual(state["positions"]["BTCUSDT"]["entry_price"], 105)
        self.assertEqual(len(msgs), 1)
        self.assertIn("BTC: ВХОД", msgs[0])
        self.assertIn("Цена: 105.00", msgs[0])
        self.assertIn("Уровень выхода: 99.00", msgs[0])

    def test_no_second_entry_when_already_open(self):
        state = {"positions": {"BTCUSDT": {"entry_price": 90, "entry_date": "d0"}}}
        msgs = bot.process(state, {"BTCUSDT": candles(FLAT + [105])}, SATURDAY)
        self.assertEqual(msgs, [])
        self.assertEqual(state["positions"]["BTCUSDT"]["entry_price"], 90)

    def test_exit_closes_position_and_reports(self):
        state = {"positions": {"ETHUSDT": {"entry_price": 80, "entry_date": "d0"}}}
        msgs = bot.process(state, {"ETHUSDT": candles(FLAT + [96])}, SATURDAY)
        self.assertEqual(state["positions"], {})
        self.assertIn("ETH: ВЫХОД", msgs[0])
        self.assertIn("Уровень выхода: 99.00", msgs[0])
        self.assertIn("+20.0%", msgs[0])

    def test_exit_ignored_without_position(self):
        state = {"positions": {}}
        self.assertEqual(bot.process(state, {"ETHUSDT": candles(FLAT + [50])}, SATURDAY), [])

    def test_sunday_summary(self):
        state = {"positions": {"SOLUSDT": {"entry_price": 50, "entry_date": "d0"}}}
        msgs = bot.process(state, {"SOLUSDT": candles(FLAT)}, SUNDAY)
        self.assertEqual(len(msgs), 1)
        self.assertIn("SOL", msgs[0])
        self.assertIn("+100.0%", msgs[0])

    def test_sunday_summary_without_positions(self):
        msgs = bot.process({"positions": {}}, {"BNBUSDT": candles(FLAT)}, SUNDAY)
        self.assertIn("открытых позиций нет", msgs[0])


if __name__ == "__main__":
    unittest.main()
