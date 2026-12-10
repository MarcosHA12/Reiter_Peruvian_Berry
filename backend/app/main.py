import uuid
from datetime import datetime
from io import BytesIO
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps

from . import auth, db, detector, reiter_dashboard, stations

BASE = Path(__file__).resolve().parent.parent
UPLOADS = BASE / "uploads"
(UPLOADS / "original").mkdir(parents=True, exist_ok=True)
(UPLOADS / "annotated").mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Inspección de calidad y condición de arándano")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
db.init_db()
auth.bootstrap()
app.include_router(auth.router)
app.include_router(reiter_dashboard.router)
app.include_router(stations.router)
app.include_router(stations.farms_router)


@app.get("/health")
def health():
    return {"status": "ok", "model": detector.model_info()}


@app.post("/api/detect")
def detect_defects(file: UploadFile = File(...), lote: str = Form(""),
                   module: str = Form("", max_length=60), station: str = Form("", max_length=60),
                   variety_id: int | None = Form(None, gt=0, le=9223372036854775807),
                   user=Depends(auth.current_user)):
    module, station = module.strip().upper(), station.strip().upper()
    if bool(module) != bool(station) or max(len(module), len(station)) > 60:
        raise HTTPException(422, "Indica el modulo y la caseta (hasta 60 caracteres por campo).")
    if module and not db.station_available(module, station):
        raise HTTPException(409, stations.UNAVAILABLE)
    if variety_id is not None and not db.variety_available(module, variety_id):
        raise HTTPException(409, stations.VARIETY_UNAVAILABLE)
    name = uuid.uuid4().hex + ".jpg"
    orig_rel, ann_rel = f"original/{name}", f"annotated/{name}"
    orig, ann = UPLOADS / orig_rel, UPLOADS / ann_rel
    try:
        img = Image.open(file.file)
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.save(orig, "JPEG", quality=90)
    except Exception:
        raise HTTPException(400, "El archivo no es una imagen válida")
    try:
        dets = detector.detect(str(orig), str(ann))
    except Exception as e:
        orig.unlink(missing_ok=True)
        raise HTTPException(500, f"Error en la inferencia: {e}")
    try:
        det_id = db.insert(lote.strip(), orig_rel, ann_rel, dets, user["id"], user["full_name"],
                           module=module, station=station, variety_id=variety_id)
    except Exception as error:
        orig.unlink(missing_ok=True)
        ann.unlink(missing_ok=True)
        if isinstance(error, db.StationUnavailable):
            raise HTTPException(409, stations.UNAVAILABLE) from error
        if isinstance(error, db.VarietyUnavailable):
            raise HTTPException(409, stations.VARIETY_UNAVAILABLE) from error
        raise
    return auth.present(db.get(det_id))


@app.get("/api/detections")
def list_detections(limit: int = 200, only_defects: bool = False, user=Depends(auth.current_user)):
    uid = None if user["role"] == "admin" else user["id"]  # el trabajador solo ve lo suyo
    return [auth.present(i) for i in db.list_all(min(limit, 1000), only_defects, uid)]


@app.get("/api/stats")
def get_stats(_=Depends(auth.require_admin)):
    return db.stats()


@app.delete("/api/detections/{det_id}")
def delete_detection(det_id: int, _=Depends(auth.require_admin)):
    item = db.get(det_id)
    if not item:
        raise HTTPException(404, "No encontrado")
    for key in ("image_url", "annotated_url"):
        (BASE / item[key].lstrip("/")).unlink(missing_ok=True)
    db.delete(det_id)
    return {"deleted": det_id}


@app.get("/api/report.xlsx")
def report_xlsx(request: Request, desde: str = "", hasta: str = "", _=Depends(auth.require_admin)):
    """Exporta las inspecciones y los conteos por tipo de detección."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    except ImportError:
        raise HTTPException(500, "Falta la librería openpyxl. Ejecuta: pip install openpyxl")

    rows = []
    for it in db.list_all(100000):
        dt = datetime.fromisoformat(it["created_at"]).astimezone().replace(tzinfo=None)  # hora local
        day = dt.date().isoformat()
        if (desde and day < desde) or (hasta and day > hasta):
            continue
        rows.append((it, dt))

    base = str(request.base_url)
    navy = PatternFill("solid", fgColor="16385C")
    thin = Side(style="thin", color="D5DCE3")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    tint = {"cond": "F8D7D3", "cal": "FBE3C4", "ok": "D9EFDB"}
    center = Alignment(horizontal="center", vertical="center")

    def header(ws, titles, widths):
        ws.append(titles)
        for c in ws[1]:
            c.fill, c.font, c.border, c.alignment = navy, Font(bold=True, color="FFFFFF"), box, center
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(65 + i)].width = w
        ws.row_dimensions[1].height = 24
        ws.freeze_panes = "A2"

    wb = Workbook()
    ws = wb.active
    ws.title = "Inspecciones"
    header(ws, ["ID", "Fecha y hora", "Estado", "Defectos", "Condición / dañados", "Calidad", "Detalle", "Imagen"],
           [8, 20, 15, 11, 21, 11, 50, 14])
    for it, dt in rows:
        g = {}
        for d in it["detections"]:
            n = d.get("display", d["label"])
            g[n] = g.get(n, 0) + 1
        has = it["defect_count"] > 0
        ws.append([it["id"], dt, "Con defectos" if has else "Sin defectos",
                   it["defect_count"], it["condition_count"], it["quality_count"],
                   ", ".join(f"{k} ×{v}" for k, v in g.items()), "Ver imagen"])
        r = ws.max_row
        ws.cell(r, 2).number_format = "dd/mm/yyyy hh:mm"
        key = "cond" if it["condition_count"] else "cal" if it["quality_count"] else "ok"
        ws.cell(r, 3).fill = PatternFill("solid", fgColor=tint[key])
        link = ws.cell(r, 8)
        link.hyperlink = base + auth.sign(it["annotated_url"], 7 * 86400).lstrip("/")
        link.font = Font(color="0563C1", underline="single")
        for c in ws[r]:
            c.border = box
            if c.column != 7:
                c.alignment = center
    if rows:
        ws.auto_filter.ref = ws.dimensions

    tipos = {}
    for it, _ in rows:
        for d in it["detections"]:
            k = (d.get("display", d["label"]), d.get("category", "calidad"))
            tipos[k] = tipos.get(k, 0) + 1
    by_type = wb.create_sheet("Por tipo")
    header(by_type, ["Tipo", "Categoría", "Detecciones"], [30, 20, 14])
    names = {"condicion": "Condición / dañado", "calidad": "Calidad", "sano": "Sano"}
    for (n, c), v in sorted(tipos.items(), key=lambda x: -x[1]):
        by_type.append([n, names.get(c, c), v])
    for row in by_type.iter_rows(min_row=2):
        for c in row:
            c.border = box
            if c.column > 1:
                c.alignment = center

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"inspecciones_{datetime.now():%Y%m%d_%H%M}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/")
def dashboard():
    return FileResponse(BASE / "dashboard" / "index.html")


@app.get("/dashboard/blueberry-login.webp", include_in_schema=False)
def dashboard_login_background():
    return FileResponse(BASE / "dashboard" / "blueberry-login.webp", media_type="image/webp")
