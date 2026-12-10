import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "inspections.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
DEFAULT_FARMS = ("Fundo Achirana", "Fundo Papito")


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def _run(sql, args=()):
    with closing(_conn()) as c:
        with c:
            return c.execute(sql, args).lastrowid


def _all(sql, args=()):
    with closing(_conn()) as c:
        return c.execute(sql, args).fetchall()


def _one(sql, args=()):
    rows = _all(sql, args)
    return rows[0] if rows else None


def _now():
    return datetime.now(timezone.utc).isoformat()


def init_db():
    _run(
        """CREATE TABLE IF NOT EXISTS inspections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            lote TEXT,
            image_path TEXT NOT NULL,
            annotated_path TEXT NOT NULL,
            defect_count INTEGER NOT NULL,
            condition_count INTEGER NOT NULL,
            quality_count INTEGER NOT NULL,
            detections TEXT NOT NULL
        )"""
    )
    with closing(_conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(inspections)")}
        for name, kind in (("user_id", "INTEGER"), ("captured_by", "TEXT"),
                           ("module", "TEXT"), ("station", "TEXT"),
                           ("variety_id", "INTEGER"), ("variety_name", "TEXT")):
            if name not in columns:
                conn.execute(f"ALTER TABLE inspections ADD COLUMN {name} {kind}")
        conn.execute("CREATE INDEX IF NOT EXISTS inspections_recorded ON inspections(created_at, id)")
        new_catalog = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='stations'"
        ).fetchone() is None
        conn.execute(
            "CREATE TABLE IF NOT EXISTS stations ("
            "module TEXT NOT NULL, station TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, "
            "PRIMARY KEY(module, station), CHECK(active IN (0, 1)))"
        )
        if new_catalog:
            conn.execute(
                "INSERT INTO stations(module, station) "
                "SELECT DISTINCT module, station FROM inspections WHERE module <> '' AND station <> ''"
            )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS farms (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS farm_modules ("
            "module TEXT PRIMARY KEY NOT NULL, farm_id INTEGER NOT NULL REFERENCES farms(id))"
        )
        for name in DEFAULT_FARMS:
            conn.execute(
                "INSERT INTO farms(name) VALUES (?) ON CONFLICT(name) DO UPDATE SET name=excluded.name",
                (name,),
            )
            conn.execute(
                "UPDATE farm_modules SET farm_id=(SELECT id FROM farms WHERE name=?) "
                "WHERE farm_id=(SELECT id FROM farms WHERE name=?)",
                (name, name.removeprefix("Fundo ")),
            )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS farm_varieties ("
            "id INTEGER PRIMARY KEY, farm_id INTEGER NOT NULL REFERENCES farms(id), "
            "name TEXT NOT NULL, name_key TEXT NOT NULL, UNIQUE(farm_id, name_key))"
        )
    _run(
        """CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            full_name TEXT NOT NULL,
            role TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )"""
    )
    _run("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at INTEGER NOT NULL)")


# ── Inspecciones ──
class StationUnavailable(Exception):
    pass


class VarietyUnavailable(Exception):
    pass


def list_stations(include_inactive=False, *, include_farm=False):
    where = "" if include_inactive else " WHERE s.active=1"
    if not include_farm:
        return [{**dict(row), "active": bool(row["active"])} for row in _all(
            "SELECT s.module, s.station, s.active FROM stations s" + where + " ORDER BY s.module, s.station"
        )]

    rows = _all(
        "SELECT s.module, s.station, s.active, f.name AS farm, v.id AS variety_id, v.name AS variety FROM stations s "
        "LEFT JOIN farm_modules fm ON fm.module=s.module "
        "LEFT JOIN farms f ON f.id=fm.farm_id AND f.name IN (?, ?) "
        "LEFT JOIN farm_varieties v ON v.farm_id=f.id" + where +
        " ORDER BY s.module, s.station, v.name_key",
        DEFAULT_FARMS,
    )
    stations = {}
    for row in rows:
        entry = stations.setdefault((row["module"], row["station"]), {
            "module": row["module"], "station": row["station"], "active": bool(row["active"]),
            "farm": row["farm"], "varieties": [], "variety_options": [],
        })
        if row["variety"] is not None:
            entry["varieties"].append(row["variety"])
            entry["variety_options"].append({"id": row["variety_id"], "name": row["variety"]})
    return list(stations.values())


def farm_catalog():
    with closing(_conn()) as conn:
        conn.execute("BEGIN")
        farms = {row["id"]: {**dict(row), "modules": [], "varieties": []}
                 for row in conn.execute("SELECT id, name FROM farms WHERE name IN (?, ?) ORDER BY name", DEFAULT_FARMS)}
        for row in conn.execute(
            "SELECT v.id, v.name, v.farm_id FROM farm_varieties v "
            "JOIN farms f ON f.id=v.farm_id WHERE f.name IN (?, ?) ORDER BY v.name_key",
            DEFAULT_FARMS,
        ):
            farms[row["farm_id"]]["varieties"].append({"id": row["id"], "name": row["name"]})
        modules = []
        for row in conn.execute(
            "SELECT DISTINCT s.module, fm.farm_id FROM stations s "
            "LEFT JOIN farm_modules fm ON fm.module=s.module ORDER BY s.module"
        ):
            farm_id = row["farm_id"] if row["farm_id"] in farms else None
            modules.append({"module": row["module"], "farm_id": farm_id})
            if farm_id is not None:
                farms[farm_id]["modules"].append(row["module"])
        return {"farms": list(farms.values()), "modules": modules}


def add_farm_variety(farm_id, name):
    with closing(_conn()) as conn, conn:
        result = conn.execute(
            "INSERT INTO farm_varieties(farm_id, name, name_key) "
            "SELECT id, ?, ? FROM farms WHERE id=? AND name IN (?, ?)",
            (name, name.casefold(), farm_id, *DEFAULT_FARMS),
        )
        return result.lastrowid if result.rowcount else None


def update_farm_variety(farm_id, variety_id, name):
    with closing(_conn()) as conn, conn:
        result = conn.execute(
            "UPDATE farm_varieties SET name=?, name_key=? WHERE id=? AND farm_id=("
            "SELECT id FROM farms WHERE id=? AND name IN (?, ?))",
            (name, name.casefold(), variety_id, farm_id, *DEFAULT_FARMS),
        )
        return result.rowcount != 0


def assign_farm(module, farm_id):
    with closing(_conn()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM stations WHERE module=?", (module,)).fetchone():
            return False
        if farm_id is None:
            conn.execute("DELETE FROM farm_modules WHERE module=?", (module,))
        else:
            if not conn.execute(
                "SELECT 1 FROM farms WHERE id=? AND name IN (?, ?)", (farm_id, *DEFAULT_FARMS)
            ).fetchone():
                return False
            conn.execute(
                "INSERT INTO farm_modules(module, farm_id) VALUES (?,?) "
                "ON CONFLICT(module) DO UPDATE SET farm_id=excluded.farm_id", (module, farm_id)
            )
        return True


def station_available(module, station):
    return _one("SELECT 1 FROM stations WHERE module=? AND station=? AND active=1", (module, station)) is not None


_CAPTURE_VARIETY = (
    "SELECT v.name FROM farm_modules fm JOIN farms f ON f.id=fm.farm_id "
    "JOIN farm_varieties v ON v.farm_id=f.id WHERE fm.module=? AND v.id=? AND f.name IN (?, ?)"
)


def variety_available(module, variety_id):
    return _one(_CAPTURE_VARIETY, (module, variety_id, *DEFAULT_FARMS)) is not None


def create_station(module, station):
    _run("INSERT INTO stations(module, station) VALUES (?,?)", (module, station))


def set_station_active(module, station, active):
    with closing(_conn()) as conn, conn:
        result = conn.execute("UPDATE stations SET active=? WHERE module=? AND station=?", (int(active), module, station))
        return result.rowcount != 0


def insert(lote, image_path, annotated_path, dets, user_id=None, captured_by="", *,
           module="", station="", variety_id=None):
    cond = sum(1 for d in dets if d.get("category") == "condicion")
    qual = sum(1 for d in dets if d.get("category") == "calidad")
    with closing(_conn()) as conn, conn:
        variety_name = None
        if variety_id is not None:
            conn.execute("BEGIN IMMEDIATE")
            variety = conn.execute(_CAPTURE_VARIETY, (module, variety_id, *DEFAULT_FARMS)).fetchone()
            if variety is None:
                raise VarietyUnavailable
            variety_name = variety["name"]
        result = conn.execute(
            "INSERT INTO inspections (created_at, lote, image_path, annotated_path, defect_count, condition_count, "
            "quality_count, detections, user_id, captured_by, module, station, variety_id, variety_name) "
            "SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,? WHERE (?='' AND ?='') OR EXISTS("
            "SELECT 1 FROM stations WHERE module=? AND station=? AND active=1)",
            (_now(), lote, image_path, annotated_path, cond + qual, cond, qual, json.dumps(dets), user_id, captured_by,
             module, station, variety_id, variety_name, module, station, module, station),
        )
        if not result.rowcount:
            raise StationUnavailable
        return result.lastrowid


def _row(r):
    return {
        "id": r["id"],
        "created_at": r["created_at"],
        "lote": r["lote"] or "",
        "module": r["module"] or "",
        "station": r["station"] or "",
        "variety_id": r["variety_id"],
        "variety_name": r["variety_name"],
        "captured_by": r["captured_by"] or "",
        "user_id": r["user_id"],
        "image_url": "/uploads/" + r["image_path"],
        "annotated_url": "/uploads/" + r["annotated_path"],
        "defect_count": r["defect_count"],
        "condition_count": r["condition_count"],
        "quality_count": r["quality_count"],
        "detections": json.loads(r["detections"]),
    }


def get(det_id):
    r = _one("SELECT * FROM inspections WHERE id=?", (det_id,))
    return _row(r) if r else None


def list_all(limit=200, only_defects=False, user_id=None):
    where, args = [], []
    if only_defects:
        where.append("defect_count > 0")
    if user_id is not None:
        where.append("user_id = ?")
        args.append(user_id)
    sql = "SELECT * FROM inspections" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
    return [_row(r) for r in _all(sql, (*args, limit))]


def delete(det_id):
    _run("DELETE FROM inspections WHERE id=?", (det_id,))


def _dashboard_filters(bounds, module, station):
    conditions = ["created_at >= ?", "created_at < ?"]
    args = list(bounds)
    if module:
        conditions.append("module = ?")
        args.append(module)
    if station:
        conditions.append("station = ?")
        args.append(station)
    return " FROM inspections WHERE " + " AND ".join(conditions), args


_DASHBOARD_COLUMNS = (
    "id, created_at, lote, captured_by, module, station, condition_count, quality_count, "
    "json_array_length(detections) AS fruits"
)


def dashboard_inspections(bounds, limit, offset, module="", station="", group=False):
    where, args = _dashboard_filters(bounds, module, station)
    with closing(_conn()) as conn:
        conn.execute("BEGIN")
        summary = conn.execute(
            "SELECT COUNT(*) AS images, MAX(created_at) AS last_capture, "
            "COALESCE(SUM(json_array_length(detections)), 0) AS fruits, "
            "COALESCE(SUM(quality_count), 0) AS quality, "
            "COALESCE(SUM(condition_count), 0) AS damaged" + where,
            args,
        ).fetchone()
        rows = conn.execute(
            "SELECT " + _DASHBOARD_COLUMNS + where + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (*args, limit, offset),
        ).fetchall() if limit else []
        groups = conn.execute(
            "SELECT COALESCE(module, '') AS module, COALESCE(station, '') AS station, COUNT(*) AS images, "
            "MAX(created_at) AS last_capture, "
            "CASE WHEN COUNT(*) > 1 AND COALESCE(module, '') <> '' AND COALESCE(station, '') <> '' "
            "THEN (julianday(MAX(created_at)) - julianday(MIN(created_at))) * 1440 / (COUNT(*) - 1) "
            "END AS interval_minutes" + where + " GROUP BY 1, 2 ORDER BY 1, 2",
            args,
        ).fetchall() if group else []
    return {"summary": dict(summary), "rows": [dict(row) for row in rows],
            "groups": [dict(row) for row in groups]}


def dashboard_export(bounds, module, station):
    where, args = _dashboard_filters(bounds, module, station)
    with closing(_conn()) as conn:
        yield from conn.execute("SELECT " + _DASHBOARD_COLUMNS + where + " ORDER BY created_at DESC, id DESC", args)


def owner_of(rel_path):
    r = _one("SELECT user_id FROM inspections WHERE image_path=? OR annotated_path=?", (rel_path, rel_path))
    return r["user_id"] if r else None


def stats():
    items = list_all(limit=100000)
    groups = {}
    for it in items:
        for d in it["detections"]:
            g = groups.setdefault(d["label"], {"label": d["label"], "display": d.get("display", d["label"]),
                                               "category": d.get("category", "calidad"), "count": 0})
            g["count"] += 1
    return {
        "total_images": len(items),
        "images_with_defects": sum(1 for i in items if i["defect_count"] > 0),
        "condition_defects": sum(i["condition_count"] for i in items),
        "quality_defects": sum(i["quality_count"] for i in items),
        "by_label": sorted(groups.values(), key=lambda g: -g["count"]),
    }


# ── Usuarios y sesiones ──
def create_user(username, full_name, role, pw_hash):
    return _run("INSERT INTO users (username, full_name, role, password_hash, active, created_at) VALUES (?,?,?,?,1,?)",
                (username, full_name, role, pw_hash, _now()))


def _u(r):
    return dict(r) if r else None


def user_by_name(name):
    return _u(_one("SELECT * FROM users WHERE username=?", (name,)))


def get_user(uid):
    return _u(_one("SELECT * FROM users WHERE id=?", (uid,)))


def list_users():
    return [dict(r) for r in _all("SELECT * FROM users ORDER BY id")]


def count_users():
    return _one("SELECT COUNT(*) AS c FROM users")["c"]


def count_active_admins():
    return _one("SELECT COUNT(*) AS c FROM users WHERE role='admin' AND active=1")["c"]


def update_user(uid, fields):
    allowed = {"full_name", "role", "active", "password_hash"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if fields:
        _run(f"UPDATE users SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), uid))


def create_session(token_hash, uid, expires_at):
    _run("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?,?,?)", (token_hash, uid, expires_at))


def session_user(token_hash, now):
    return _u(_one("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
                   "WHERE s.token_hash=? AND s.expires_at>? AND u.active=1", (token_hash, now)))


def delete_session(token_hash):
    _run("DELETE FROM sessions WHERE token_hash=?", (token_hash,))


def delete_user_sessions(uid):
    _run("DELETE FROM sessions WHERE user_id=?", (uid,))


def purge_sessions(now):
    _run("DELETE FROM sessions WHERE expires_at<=?", (now,))
