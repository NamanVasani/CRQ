"""Builds the FastAPI app: logging, startup/shutdown (lifespan) and routes."""
import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app import monitoring
from app.api import ai, alerts, assessments, audit, auth, backups, calibration, customer, exports, findings, inventory, live, orgs, planner, report, risk, routes
from app.auth.middleware import AuthMiddleware
from app.config import WEB_DIR
from app.db.seed import seed_assets
from app.db.session import engine
from app.demo import public as public_demo
from app.intel import lookup, scores
from app.services.assessment import recalculate_if_engine_changed
from app.services.refresh import start_scheduler, stop_waiting

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
monitoring.init_error_reporting()   # S9-T4: optional Sentry; off unless SENTRY_DSN is set; no personal data


@asynccontextmanager
async def lifespan(app):
    seed_assets()
    try:   # merge-habits: one recalculation when the engine's random years changed (see app.services.assessment)
        recalculate_if_engine_changed()
    except Exception:   # never stop CRQ from starting; the next change recalculates anyway
        logging.getLogger(__name__).exception("start-up recalculation failed")
    if public_demo.enabled():   # S9-T3: the shared demo log-in exists (demo database only, checked in app.config)
        public_demo.ensure_accounts(engine)
    if lookup.queue_enabled():   # downloads cut short by a restart carry on in the background
        threading.Thread(target=scores.resume, name="crq-resume", daemon=True).start()
    task = asyncio.create_task(live.live_feed_loop())
    scheduler = start_scheduler()   # daily threat-data refresh (S3-T2)
    yield
    stop_waiting()   # fix-8: a catch-up refresh still waiting to start gives up
    if scheduler:
        scheduler.shutdown(wait=False)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="Evergreen Cyber Risk Quantification", lifespan=lifespan)
# S7-T1: every page, API call and the WebSocket need a logged-in user (except the login page itself).
app.add_middleware(AuthMiddleware)
app.include_router(auth.router)
app.include_router(orgs.router)
app.include_router(routes.router)
app.include_router(live.router)
app.include_router(inventory.router)
app.include_router(findings.router)
app.include_router(risk.router)
app.include_router(assessments.router)
app.include_router(planner.router)
app.include_router(report.router)
app.include_router(exports.router)
app.include_router(backups.router)
app.include_router(audit.router)
app.include_router(alerts.router)   # S8-T1
app.include_router(ai.router)       # S8-T3
app.include_router(customer.router)  # V2-P1: customer UI v2
app.include_router(customer.page_router)  # V2-P3: /summary, the 1-page owner summary
app.include_router(calibration.router)  # RISK-T5: sources behind the loss figures
# CSS, JavaScript and Chart.js served by CRQ itself, so the dashboard works offline (S1-T12).
app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")
