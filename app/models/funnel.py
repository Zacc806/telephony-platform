from __future__ import annotations

from enum import Enum as PyEnum


class FunnelStage(PyEnum):
    """
    Real-estate sales funnel stages (Воронка АТС, Р0–Р13). This tracks the CRM
    funnel position of a lead, in parallel with the operational LeadStatus
    (callable / in-progress / terminal). Bitrix24 syncs the funnel stage.
    """
    R0 = "R0"    # Новая заявка — new application, touch within 1–2 min
    R1 = "R1"    # Попросил перезвонить — asked to call back (scheduled time)
    R2 = "R2"    # Квалифицирован — qualified, no meeting yet, known callback time
    R3 = "R3"    # Записан на встречу — booked meeting, confirm day-before/day-of
    R4 = "R4"    # Записан на встречу — didn't happen, remind another day
    R5 = "R5"    # Записан на встречу — repeat of R4
    R6 = "R6"    # Недошёл до встречи — no-show, repeat daily until status → R3
    R7 = "R7"    # Недозвон 1 — no-answer round 1: 3 touches now + WhatsApp
    R8 = "R8"    # Недозвон 2 — no-answer round 2: 3 touches over the day + WhatsApp
    R9 = "R9"    # Попросил перезвонить (после недозвона) — callback after no-answer
    R10 = "R10"  # Квалифицирован (после недозвона) — qualified after no-answer
    R11 = "R11"  # Записан на встречу — booked meeting (confirm)
    R12 = "R12"  # Записан на встречу — didn't happen, remind another day
    R13 = "R13"  # Записан на встречу — repeat of R4


# CRM (Bitrix24) status names per funnel stage, for sync/display.
FUNNEL_CRM_NAMES: dict[FunnelStage, str] = {
    FunnelStage.R0: "Новая заявка",
    FunnelStage.R1: "Попросил перезвонить",
    FunnelStage.R2: "Квалифицирован",
    FunnelStage.R3: "Записан на встречу в ОП",
    FunnelStage.R4: "Записан на встречу в ОП",
    FunnelStage.R5: "Записан на встречу в ОП",
    FunnelStage.R6: "Недошел до встречи",
    FunnelStage.R7: "Недозвон 1",
    FunnelStage.R8: "Недозвон 2",
    FunnelStage.R9: "Попросил перезвонить",
    FunnelStage.R10: "Квалифицирован",
    FunnelStage.R11: "Записан на встречу в ОП",
    FunnelStage.R12: "Записан на встречу в ОП",
    FunnelStage.R13: "Записан на встречу в ОП",
}
