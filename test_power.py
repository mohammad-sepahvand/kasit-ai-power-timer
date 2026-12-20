from datetime import datetime
import unittest

from main import UsageAlerts, duration_seconds, target_today

class TimerTests(unittest.TestCase):
    def test_duration_accepts_latin_and_persian_digits(self):
        for hours, minutes in [('1', '00'), ('۱', '۰۰')]:
            self.assertEqual(duration_seconds(hours, minutes), 3600)

    def test_duration_bounds(self):
        self.assertEqual(duration_seconds(0, 1), 60)
        self.assertEqual(duration_seconds(23, 59), 86340)
        for hours, minutes in ((0, 0), (24, 0), (1, 60), (-1, 0)):
            with self.assertRaises(ValueError):
                duration_seconds(hours, minutes)

    def test_clock_does_not_roll_to_tomorrow(self):
        now=datetime(2026,1,1,23,55)
        self.assertEqual(target_today(11,58,'PM',now),now.replace(minute=58))
        with self.assertRaises(ValueError):
            target_today(12,1,'AM',now)

    def test_alert_needs_fresh_samples(self):
        tracker=UsageAlerts()
        rows=[dict(label='CPU',value=99)]
        for observed in (101,104,106):
            self.assertFalse(tracker.update(rows,100,observed)[1])
        for fresh in (110,113):
            self.assertFalse(tracker.update(rows,fresh,fresh)[1])
        self.assertEqual(tracker.update(rows,116,116),({'CPU'},True))

if __name__=='__main__': unittest.main()
