"""Builds the FastAPI app: logging, startup/shutdown (lifespan) and routes."""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import live, routes
from app.db.seed import seed_assets

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(app):
    seed_assets()
    task = asyncio.create_task(live.live_feed_loop())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Evergreen Cyber Risk Quantification", lifespan=lifespan)
app.include_router(routes.router)
app.include_router(live.router)
