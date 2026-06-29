"""
Seed the default status-transition ruleset reproducing the platform's built-in
lead lifecycle behavior. Idempotent (skips rules whose name already exists).

Usage: python scripts/seed_transition_rules.py

Prerequisites:
1. PostgreSQL running and accessible
2. Migrations applied: alembic upgrade head
3. Correct DATABASE_URL in .env

After seeding, rules are editable at runtime via the /transition-rules API.
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database import AsyncSessionLocal
from app.services.transition_rule_service import TransitionRuleService
from app.services.default_transition_rules import default_rules


async def seed():
    rules = default_rules()
    print(f"Seeding {len(rules)} transition rules...")
    created = 0
    skipped = 0
    async with AsyncSessionLocal() as db:
        svc = TransitionRuleService(db)
        for rule in rules:
            try:
                await svc.create(rule)
                print(f"  + {rule.name}")
                created += 1
            except ValueError:
                print(f"  - {rule.name} already exists, skipping")
                skipped += 1
    print(f"\nDone: {created} created, {skipped} skipped.")


if __name__ == "__main__":
    asyncio.run(seed())
