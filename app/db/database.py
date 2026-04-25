import asyncio
import logging
import asyncpg
from app.config import settings

logger = logging.getLogger(__name__)
_pool: asyncpg.Pool | None = None


async def init_db() -> None:
    global _pool
    for attempt in range(5):
        try:
            _pool = await asyncpg.create_pool(
                dsn=settings.database_url,
                min_size=2,
                max_size=10,
                command_timeout=30,
            )
            await _run_migrations()
            logger.info("Database initialized successfully")
            return
        except Exception as e:
            logger.warning(f"Database connection attempt {attempt + 1} failed: {e}")
            if attempt == 4:
                raise
            await asyncio.sleep(2)


async def close_db() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool not initialised.")
    return _pool


async def _run_migrations() -> None:
    migrations = [
        """
        CREATE TABLE IF NOT EXISTS orders (
            id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id         UUID NOT NULL,
            restaurant_id   TEXT NOT NULL,
            status          TEXT NOT NULL DEFAULT 'pending',
            total_price     NUMERIC(10, 2) NOT NULL,
            delivery_address TEXT NOT NULL,
            is_paid         BOOLEAN NOT NULL DEFAULT FALSE,
            payment_id      TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS order_items (
            id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            order_id    UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
            item_id     TEXT NOT NULL,
            name        TEXT NOT NULL,
            quantity    INTEGER NOT NULL CHECK (quantity > 0),
            unit_price  NUMERIC(10, 2) NOT NULL
        );
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id);
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
        """,
    ]
    async with get_pool().acquire() as conn:
        for sql in migrations:
            await conn.execute(sql)
