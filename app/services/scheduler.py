from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

ALMATY_TZ = ZoneInfo("Asia/Almaty")

ATTEMPT_DELAYS = {
    1: 0,
    2: 20 * 60,
    3: 60 * 60,
    4: 3 * 60 * 60,
    5: 5 * 60 * 60,
}

WORK_HOUR_START = 9
WORK_HOUR_END = 20


@dataclass
class CallSchedule:
    delay_seconds: int = 0
    should_call: bool = True
    send_whatsapp: bool = False
    is_next_day: bool = False
    is_night_delay: bool = False
    is_exhausted: bool = False
    scheduled_at: datetime | None = None


class SchedulerService:
    """
    Pure business logic for call scheduling.
    No DB or Celery dependencies — fully testable in isolation.
    All methods accept `now` for deterministic tests.
    """

    def is_working_hours(self, now: datetime) -> bool:
        local = now.astimezone(ALMATY_TZ)
        return WORK_HOUR_START <= local.hour < WORK_HOUR_END

    def next_morning(self, now: datetime) -> datetime:
        """Return 09:00 next day in Almaty timezone (as UTC)."""
        local = now.astimezone(ALMATY_TZ)
        next_day = local.date() + timedelta(days=1)
        morning_local = datetime(
            next_day.year, next_day.month, next_day.day,
            WORK_HOUR_START, 0, 0,
            tzinfo=ALMATY_TZ,
        )
        return morning_local.astimezone(timezone.utc)

    def next_call_time(self, attempt: int, now: datetime) -> CallSchedule:
        """
        Calculate scheduling parameters for the given attempt number.
        attempt: 1-based (1 = first call ever)
        now: current time with timezone
        """
        if attempt in ATTEMPT_DELAYS:
            delay = ATTEMPT_DELAYS[attempt]
            call_time = now + timedelta(seconds=delay)
            call_local = call_time.astimezone(ALMATY_TZ)

            # Is it currently night time? Defer to next morning.
            if not self.is_working_hours(now):
                morning = self.next_morning(now)
                return CallSchedule(
                    delay_seconds=int((morning - now).total_seconds()),
                    should_call=True,
                    is_night_delay=True,
                    scheduled_at=morning,
                )

            # Would this call go past 20:00?
            if call_local.hour >= WORK_HOUR_END:
                morning = self.next_morning(now)
                return CallSchedule(
                    delay_seconds=int((morning - now).total_seconds()),
                    should_call=True,
                    is_next_day=True,
                    scheduled_at=morning,
                )

            scheduled_at = now + timedelta(seconds=delay)
            return CallSchedule(
                delay_seconds=delay,
                should_call=True,
                scheduled_at=scheduled_at,
            )

        if attempt == 6:
            local = now.astimezone(ALMATY_TZ)
            next_day = local.date() + timedelta(days=1)
            call_local = datetime(
                next_day.year, next_day.month, next_day.day,
                10, 0, 0,
                tzinfo=ALMATY_TZ,
            )
            call_utc = call_local.astimezone(timezone.utc)
            delay = max(0, int((call_utc - now).total_seconds()))
            return CallSchedule(
                delay_seconds=delay,
                should_call=True,
                is_next_day=True,
                scheduled_at=call_utc,
            )

        if attempt == 7:
            return CallSchedule(
                delay_seconds=0,
                should_call=False,
                send_whatsapp=True,
            )

        return CallSchedule(
            should_call=False,
            send_whatsapp=False,
            is_exhausted=True,
        )

    def scheduled_callback(self, requested_at: datetime, now: datetime) -> CallSchedule:
        """Schedule a callback at the client's requested time."""
        delay = max(0, int((requested_at - now).total_seconds()))
        return CallSchedule(
            delay_seconds=delay,
            should_call=True,
            scheduled_at=requested_at,
        )
