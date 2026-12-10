"""Autenticación: usuarios, sesiones, roles (admin / worker) y URLs firmadas para las imágenes."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import db

BASE = Path(__file__).resolve().parent.parent
UPLOADS = BASE / "uploads"
COOKIE = "session"
TTL = {"admin": 12 * 3600, "worker": 30 * 86400}  # duración de la sesión
ITER = 390_000
USER_RE = re.compile(r"^[a-z0-9._-]{3,32}$")
router = APIRouter()
_fails = {}


def _load_secret():
    f = BASE / "data" / "secret.key"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip().encode()


SECRET = _load_secret()


# ── Contraseñas ──
def hash_pw(pw: str) -> str:
    salt = secrets.token_bytes(16)
    return f"pbkdf2${ITER}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, ITER).hex()}"


def check_pw(pw: str, stored: str) -> bool:
    try:
        _, it, salt, h = stored.split("$")
        c = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(c.hex(), h)
    except Exception:
        return False


_DUMMY = hash_pw("dummy-password")  # iguala el tiempo de respuesta cuando el usuario no existe


# ── Sesiones ──
def _th(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _token(request: Request) -> str:
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else request.cookies.get(COOKIE, "")


def current_user(request: Request):
    t = _token(request)
    u = db.session_user(_th(t), int(time.time())) if t else None
    if not u:
        raise HTTPException(401, "Sesión no válida o vencida")
    return u


def require_admin(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Solo para administradores")
    return user


def _pub(u):
    return {"id": u["id"], "username": u["username"], "worker_code": u["username"] if u["role"] == "worker" else None,
            "full_name": u["full_name"], "role": u["role"], "active": bool(u["active"])}


# ── URLs firmadas (las imágenes no son públicas) ──
def _sig(url: str, exp: int) -> str:
    return hmac.new(SECRET, f"{url}|{exp}".encode(), hashlib.sha256).hexdigest()[:32]


def sign(url: str, ttl: int = 12 * 3600) -> str:
    exp = int(time.time()) + ttl
    return f"{url}?exp={exp}&sig={_sig(url, exp)}"


def present(item):
    if not item:
        return item
    item = dict(item)
    item["image_url"], item["annotated_url"] = sign(item["image_url"]), sign(item["annotated_url"])
    return item


@router.get("/uploads/{path:path}")
def get_upload(path: str, request: Request, exp: int = 0, sig: str = ""):
    url = "/uploads/" + path
    if not (exp > time.time() and hmac.compare_digest(sig, _sig(url, exp))):
        user = current_user(request)
        if user["role"] != "admin" and db.owner_of(path) != user["id"]:
            raise HTTPException(403, "Sin acceso a esta imagen")
    f = (UPLOADS / path).resolve()
    if UPLOADS.resolve() not in f.parents or not f.is_file():
        raise HTTPException(404, "No encontrada")
    return FileResponse(f)


# ── Login ──
class LoginIn(BaseModel):
    username: Optional[str] = None
    worker_code: Optional[str] = None
    password: str


@router.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response):
    name = (body.worker_code if body.worker_code is not None else body.username or "").strip().lower()
    if not name:
        raise HTTPException(400, "Indica el código de trabajador o usuario.")
    key = (name, request.client.host if request.client else "")
    now = time.time()
    recent = [t for t in _fails.get(key, []) if now - t < 60]
    if len(recent) >= 5:
        raise HTTPException(429, "Demasiados intentos. Espera un minuto.")
    u = db.user_by_name(name)
    ok = check_pw(body.password, u["password_hash"] if u else _DUMMY)
    if not (u and ok and u["active"] and (body.worker_code is None or u["role"] == "worker")):
        _fails[key] = recent + [now]
        raise HTTPException(401, "Código, usuario o contraseña incorrectos")
    _fails.pop(key, None)
    token = secrets.token_urlsafe(32)
    db.create_session(_th(token), u["id"], int(now) + TTL[u["role"]])
    response.set_cookie(COOKIE, token, max_age=TTL[u["role"]], httponly=True, samesite="lax")
    return {"token": token, "user": _pub(u)}


@router.post("/api/auth/logout")
def logout(request: Request, response: Response):
    t = _token(request)
    if t:
        db.delete_session(_th(t))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/api/auth/me")
def me(user=Depends(current_user)):
    return _pub(user)


# ── Administración de usuarios ──
class NewUser(BaseModel):
    username: Optional[str] = None
    worker_code: Optional[str] = None
    full_name: str
    role: str = "worker"
    password: str


class EditUser(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = None


def _check_pw(pw: str):
    if len(pw) < 8:
        raise HTTPException(400, "La contraseña debe tener al menos 8 caracteres")


@router.get("/api/users")
def users(_=Depends(require_admin)):
    return [_pub(u) for u in db.list_users()]


@router.post("/api/users")
def new_user(b: NewUser, _=Depends(require_admin)):
    if b.role not in ("admin", "worker"):
        raise HTTPException(400, "Rol no válido")
    if b.role == "worker":
        name = (b.worker_code if b.worker_code is not None else b.username or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{1,32}", name) or not any(c.isalnum() for c in name):
            raise HTTPException(400, "Código de trabajador: de 1 a 32 caracteres (letras, números, punto o guion)")
    else:
        name = (b.username or "").strip().lower()
        if b.worker_code is not None or not USER_RE.fullmatch(name):
            raise HTTPException(400, "Usuario: de 3 a 32 caracteres (letras, números, punto o guion)")
    if not b.full_name.strip():
        raise HTTPException(400, "Falta el nombre completo")
    _check_pw(b.password)
    try:
        uid = db.create_user(name, b.full_name.strip(), b.role, hash_pw(b.password))
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ese código o usuario ya existe") from exc
    return _pub(db.get_user(uid))


@router.patch("/api/users/{uid}")
def edit_user(uid: int, b: EditUser, _=Depends(require_admin)):
    u = db.get_user(uid)
    if not u:
        raise HTTPException(404, "Usuario no encontrado")
    f = {}
    if b.full_name is not None and b.full_name.strip():
        f["full_name"] = b.full_name.strip()
    if b.role is not None:
        if b.role not in ("admin", "worker"):
            raise HTTPException(400, "Rol no válido")
        f["role"] = b.role
    if b.active is not None:
        f["active"] = int(b.active)
    if u["role"] == "admin" and u["active"] and (f.get("role", "admin") != "admin" or f.get("active", 1) == 0):
        if db.count_active_admins() <= 1:
            raise HTTPException(400, "Debe quedar al menos un administrador activo")
    if b.password is not None:
        _check_pw(b.password)
        f["password_hash"] = hash_pw(b.password)
    db.update_user(uid, f)
    if set(f) & {"password_hash", "role"} or f.get("active") == 0:
        db.delete_user_sessions(uid)  # fuerza a volver a ingresar
    return _pub(db.get_user(uid))


def bootstrap():
    """Crea el primer administrador si no hay usuarios (ADMIN_USER / ADMIN_PASSWORD o contraseña generada)."""
    db.purge_sessions(int(time.time()))
    if db.count_users():
        return
    name = os.getenv("ADMIN_USER", "admin").strip().lower()
    pw = os.getenv("ADMIN_PASSWORD") or secrets.token_urlsafe(9)
    db.create_user(name, "Administrador", "admin", hash_pw(pw))
    print("=" * 62)
    print(f" Administrador creado. Usuario: {name}")
    if not os.getenv("ADMIN_PASSWORD"):
        print(f" Contraseña inicial: {pw}   (guárdala: no se vuelve a mostrar)")
    print("=" * 62)
