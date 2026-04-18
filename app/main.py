import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.db.database import init_db, close_db
from app.core.events import init_rabbitmq, close_rabbitmq
from app.api import orders
from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:     %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await init_rabbitmq()
    yield
    await close_rabbitmq()
    await close_db()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    docs_url="/api/orders/docs",
    lifespan=lifespan,
)

app.include_router(orders.router)


@app.get("/health")
async def health():
    return {"status": "ok", "service": settings.app_name}
