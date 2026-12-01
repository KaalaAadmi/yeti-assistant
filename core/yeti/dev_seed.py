"""The four fake household members for development. Seeded from code, never by a migration, so a
migration run in production can never create them. Fixed ids make seeding safe to repeat."""

import logging
from dataclasses import replace
from uuid import NAMESPACE_DNS, uuid5

from yeti.auth import User, UserStore
from yeti.settings import Settings

log = logging.getLogger(__name__)

DEV_USERS = [
    User(uuid5(NAMESPACE_DNS, f"{role}.dev.yeti"), name, role)
    for role, name in (
        ("owner", "Arnav"),
        ("partner", "Priya"),
        ("flatmate", "Marco"),
        ("guest", "Jess"),
    )
]


async def seed_dev_users(settings: Settings, store: UserStore) -> bool:
    """Add the fake users that are missing. Does nothing at all outside development."""
    if not settings.is_dev:
        return False
    await store.add_missing(
        [replace(u, personality=settings.yeti_personality_default) for u in DEV_USERS]
    )
    return True
