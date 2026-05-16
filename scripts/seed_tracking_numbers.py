"""
Load 30 virtual Freedom tracking numbers into the database.
Usage: python scripts/seed_tracking_numbers.py

Prerequisites:
1. PostgreSQL running and accessible
2. Migrations applied: alembic upgrade head
3. Correct DATABASE_URL in .env
Replace placeholder numbers with real Freedom numbers before production use.
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import AsyncSessionLocal
from app.services.tracking_service import TrackingService
from app.schemas.tracking_number import TrackingNumberCreate

TRACKING_NUMBERS = [
    # Real estate project websites
    ("77010000001", "site_zk_ura",         "Сайт ЖК Ура"),
    ("77010000002", "site_zk_aurora",      "Сайт ЖК Аврора"),
    ("77010000003", "site_zk_premium",     "Сайт ЖК Премиум"),
    ("77010000004", "site_zk_central",     "Сайт ЖК Центральный"),
    ("77010000005", "site_zk_park",        "Сайт ЖК Парковый"),
    # Instagram
    ("77010000006", "instagram",           "Instagram реклама общая"),
    ("77010000007", "instagram_stories",   "Instagram Stories"),
    ("77010000008", "instagram_feed",      "Instagram Feed"),
    ("77010000009", "instagram_reels",     "Instagram Reels"),
    ("77010000010", "instagram_bio",       "Instagram Bio Link"),
    # Facebook
    ("77010000011", "facebook",            "Facebook реклама общая"),
    ("77010000012", "facebook_feed",       "Facebook Feed"),
    ("77010000013", "facebook_stories",    "Facebook Stories"),
    ("77010000014", "facebook_messenger",  "Facebook Messenger"),
    # Google
    ("77010000015", "google_search",       "Google Search Ads"),
    ("77010000016", "google_display",      "Google Display Ads"),
    ("77010000017", "google_youtube",      "YouTube реклама"),
    # Kazakhstan marketplaces
    ("77010000018", "kaspi",               "Kaspi объявления"),
    ("77010000019", "krisha",              "Krisha.kz"),
    ("77010000020", "kolesa",              "Kolesa.kz"),
    # Offline channels
    ("77010000021", "banner_outdoor",      "Билборд наружная реклама"),
    ("77010000022", "banner_indoor",       "Реклама в лифтах/подъездах"),
    ("77010000023", "radio",               "Радио реклама"),
    ("77010000024", "tv",                  "ТВ реклама"),
    ("77010000025", "newspaper",           "Газета/журнал"),
    # Partner channels
    ("77010000026", "partner_bank",        "Партнёр: банк"),
    ("77010000027", "partner_agency",      "Партнёр: агентство"),
    ("77010000028", "referral",            "Реферальная программа"),
    # Other
    ("77010000029", "direct",              "Прямой звонок (без рекламы)"),
    ("77010000030", "unknown",             "Неизвестный источник"),
]


async def seed():
    print(f"Seeding {len(TRACKING_NUMBERS)} tracking numbers...")
    created = 0
    skipped = 0

    async with AsyncSessionLocal() as db:
        svc = TrackingService(db)
        for phone, channel, description in TRACKING_NUMBERS:
            try:
                await svc.create(TrackingNumberCreate(
                    phone_number=phone,
                    channel=channel,
                    description=description,
                    is_active=True,
                ))
                print(f"  + {phone} -> {channel}")
                created += 1
            except ValueError:
                print(f"  - {phone} already exists, skipping")
                skipped += 1

    print(f"\nDone: {created} created, {skipped} skipped.")


if __name__ == "__main__":
    asyncio.run(seed())
