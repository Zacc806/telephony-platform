from datetime import datetime, timezone, timedelta
import pytest
from app.services.scheduler import SchedulerService, CallSchedule


def make_dt(hour: int, minute: int = 0, day_offset: int = 0) -> datetime:
    """Create datetime in Almaty timezone (UTC+5) at given hour."""
    from zoneinfo import ZoneInfo
    ALMATY_TZ = ZoneInfo("Asia/Almaty")
    local = datetime(2026, 5, 18, hour, minute, tzinfo=ALMATY_TZ)
    return (local + timedelta(days=day_offset)).astimezone(timezone.utc)


class TestSchedulerService:
    def setup_method(self):
        self.svc = SchedulerService()

    def test_attempt_1_is_immediate(self):
        """First attempt — immediate (0 seconds)."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.delay_seconds == 0
        assert schedule.should_call is True

    def test_attempt_2_is_20_minutes(self):
        """Second attempt — 20 minutes delay."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=2, now=now)
        assert schedule.delay_seconds == 20 * 60
        assert schedule.should_call is True

    def test_attempt_3_is_1_hour(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=3, now=now)
        assert schedule.delay_seconds == 60 * 60

    def test_attempt_4_is_3_hours(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=4, now=now)
        assert schedule.delay_seconds == 3 * 60 * 60

    def test_attempt_5_is_5_hours(self):
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=5, now=now)
        assert schedule.delay_seconds == 5 * 60 * 60

    def test_attempt_5_capped_at_20_00(self):
        """Attempt 5 after 15:00 would go past 20:00 — must defer to next morning."""
        now = make_dt(16, 30)  # 16:30 + 5h = 21:30 > 20:00
        schedule = self.svc.next_call_time(attempt=5, now=now)
        assert schedule.should_call is True
        assert schedule.is_next_day is True

    def test_attempt_6_is_next_day_10am(self):
        """Sixth attempt — next day at 10:00 Almaty."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=6, now=now)
        assert schedule.is_next_day is True
        assert schedule.should_call is True

    def test_attempt_7_is_whatsapp(self):
        """Seventh attempt — send WhatsApp, do not call."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=7, now=now)
        assert schedule.should_call is False
        assert schedule.send_whatsapp is True

    def test_attempt_above_7_is_exhausted(self):
        """After 7 attempts — lead is exhausted."""
        now = make_dt(12, 0)
        schedule = self.svc.next_call_time(attempt=8, now=now)
        assert schedule.should_call is False
        assert schedule.send_whatsapp is False
        assert schedule.is_exhausted is True

    def test_night_hours_delay_to_morning(self):
        """Call at night (22:00 Almaty) — delayed to 09:00 next morning."""
        now = make_dt(22, 0)
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.is_night_delay is True
        assert schedule.should_call is True

    def test_daytime_is_not_night(self):
        """Call at 10:00 — not night time."""
        now = make_dt(10, 0)
        schedule = self.svc.next_call_time(attempt=1, now=now)
        assert schedule.is_night_delay is False

    def test_scheduled_callback_uses_requested_time(self):
        """Client requested callback at specific time — use it."""
        now = make_dt(10, 0)
        requested_at = make_dt(20, 0)
        schedule = self.svc.scheduled_callback(requested_at=requested_at, now=now)
        expected_delay = int((requested_at - now).total_seconds())
        assert schedule.delay_seconds == expected_delay
        assert schedule.should_call is True


def test_working_hours():
    """09:00–19:59 Almaty = working hours."""
    svc = SchedulerService()
    assert svc.is_working_hours(make_dt(9, 0)) is True
    assert svc.is_working_hours(make_dt(19, 59)) is True
    assert svc.is_working_hours(make_dt(20, 0)) is False
    assert svc.is_working_hours(make_dt(8, 59)) is False
    assert svc.is_working_hours(make_dt(0, 0)) is False
