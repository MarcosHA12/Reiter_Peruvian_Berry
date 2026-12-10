"""Lectura de inspecciones para el servidor web de Reiter."""
import csv
import io
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse

from . import db

UPLOADS = Path(__file__).resolve().parent.parent / "uploads"


def require_dashboard_key(authorization: str = Header(default="")):
    key = os.getenv("REITER_DASHBOARD_TOKEN", "")
    if not key or not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
        raise HTTPException(401, "Acceso de integración requerido")


router = APIRouter(prefix="/api/integration/reiter", dependencies=[Depends(require_dashboard_key)])


def _bounds(start, stop):
    if start.utcoffset() is None or stop.utcoffset() is None or start >= stop:
        raise HTTPException(422, "Periodo inválido")
    return tuple(date.astimezone(timezone.utc).isoformat() for date in (start, stop))


@router.get("/inspections")
def inspections(start: datetime, stop: datetime, limit: int = Query(25, ge=0, le=100),
                offset: int = Query(0, ge=0, le=1000000000), module: str = Query("", max_length=60),
                station: str = Query("", max_length=60), group: bool = False):
    return db.dashboard_inspections(_bounds(start, stop), limit, offset, module, station, group)


def _spreadsheet(value):
    text = "" if value is None else str(value)
    return "'" + text if text.lstrip()[:1] in ("=", "+", "-", "@") or text.startswith(("\t", "\r")) else text


@router.get("/inspections.csv")
def export_inspections(start: datetime, stop: datetime, module: str = Query("", max_length=60),
                       station: str = Query("", max_length=60)):
    bounds = _bounds(start, stop)
    lima = ZoneInfo("America/Lima")

    def csv_rows():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        yield "\ufeff"
        writer.writerow(["Inspección", "Registro (Lima)", "Módulo", "Caseta", "Lote", "Operador",
                         "Arándanos detectados", "Defectos de calidad", "Daños de condición"])
        yield buffer.getvalue()
        for row in db.dashboard_export(bounds, module, station):
            buffer.seek(0)
            buffer.truncate()
            fecha = datetime.fromisoformat(row["created_at"]).astimezone(lima).isoformat()
            writer.writerow([row["id"], fecha, *[_spreadsheet(row[k]) for k in
                            ("module", "station", "lote", "captured_by")],
                            row["fruits"], row["quality_count"], row["condition_count"]])
            yield buffer.getvalue()

    return StreamingResponse(csv_rows(), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="inspecciones-reiter.csv"'})


@router.get("/inspections/{inspection_id}/photo")
def photo(inspection_id: int):
    item = db.get(inspection_id)
    if not item:
        raise HTTPException(404, "Inspección no encontrada")
    path = (UPLOADS.parent / item["annotated_url"].lstrip("/")).resolve()
    if not path.is_relative_to(UPLOADS.resolve()) or not path.is_file():
        raise HTTPException(404, "Foto no encontrada")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
