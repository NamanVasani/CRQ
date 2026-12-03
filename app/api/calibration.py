"""RISK-T5: GET /api/v2/calibration — where CRQ's loss sizes, frequencies, risk levels and task costs come from.

Returns the public reports used (name, year, page, URL, fit for Indian SMEs), every calibrated constant with its
basis (sourced / adjusted / estimate) and the review-by date, plus a short "based_on" line for the screens
("Based on: Cyentia IRIS 2025, Verizon DBIR 2025, …"). Read-only and the same for every organisation.
"""
from fastapi import APIRouter, Request

from app import calibration
from app.auth.scope import need

router = APIRouter(prefix="/api/v2")


@router.get("/calibration")
def calibration_sources(request: Request):
    need(request)
    return calibration.public()
