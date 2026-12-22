"""A-45：设置/白名单读改写串行，两个并发加人不能互相覆盖。"""
from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy.ext.asyncio import create_async_engine

from langbot.pkg.entity.persistence.product import ProductSetting
from langbot.pkg.product.channels import ProductChannelService, normalize_platform
from langbot.pkg.product.settings.store import ProductSettingsStore


class _FakePersistence:
    def __init__(self, conn):
        self.conn = conn

    async def execute_async(self, statement):
        result = await self.conn.execute(statement)
        await self.conn.commit()
        return result


class _FakeAp:
    def __init__(self, conn):
        self.persistence_mgr = _FakePersistence(conn)
        self.logger = None


async def _run(tmp: Path) -> None:
    engine = create_async_engine(f'sqlite+aiosqlite:///{tmp / "langbot.db"}')
    async with engine.begin() as conn:
        await conn.run_sync(lambda sync: ProductSetting.__table__.create(sync, checkfirst=True))
    async with engine.connect() as conn:
        ap = _FakeAp(conn)
        store = ProductSettingsStore(ap)
        ap.product_settings = store
        service = ProductChannelService(ap)

        from langbot.pkg.product.settings import store as store_mod

        original = store_mod.ProductSettingsStore.values

        async def slow_values(self):
            values = await original(self)
            await asyncio.sleep(0.05)  # widen the read-modify-write race
            return values

        store_mod.ProductSettingsStore.values = slow_values
        try:
            await asyncio.gather(
                service.add_inbound_sender('wechat', 'u1'),
                service.add_inbound_sender('telegram', 'u2'),
            )
            allow = (await store.values())['inbound_allowlist_json']
            assert allow == {
                normalize_platform('wechat'): ['u1'],
                normalize_platform('telegram'): ['u2'],
            }, allow

            await store.write({'inbound_allowlist_json': None})
            await asyncio.gather(
                service.add_inbound_sender('wechat', 'u1'),
                service.add_inbound_sender('wechat', 'u2'),
            )
            allow = (await store.values())['inbound_allowlist_json']
            peers = allow[normalize_platform('wechat')]
            assert sorted(peers) == ['u1', 'u2'], allow
        finally:
            store_mod.ProductSettingsStore.values = original
    await engine.dispose()


def test_concurrent_allowlist_updates_do_not_lose_entries(tmp_path: Path):
    asyncio.run(_run(tmp_path))
