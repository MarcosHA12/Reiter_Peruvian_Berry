"""Ubicaciones de captura configuradas por administradores de Reiter."""
import sqlite3
from unicodedata import normalize

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import auth, db

UNAVAILABLE = "Esa caseta ya no está disponible. Actualiza los módulos y casetas y vuelve a elegir."
VARIETY_UNAVAILABLE = "Esa variedad ya no está disponible para el módulo. Actualiza las ubicaciones y vuelve a elegir."
router = APIRouter(prefix="/api/stations")
farms_router = APIRouter(prefix="/api/farms", dependencies=[Depends(auth.require_admin)])


class FarmVariety(BaseModel):
    name: str = Field(max_length=80)

    def clean_name(self):
        name = normalize("NFC", self.name.strip())
        if not name:
            raise HTTPException(422, "Indica el nombre de la variedad.")
        return name


class FarmAssignment(BaseModel):
    module: str = Field(max_length=60)
    farm_id: int | None


@farms_router.get("")
def list_farms():
    return db.farm_catalog()


@farms_router.post("/{farm_id}/varieties", status_code=201)
def add_variety(farm_id: int, body: FarmVariety):
    name = body.clean_name()
    try:
        variety_id = db.add_farm_variety(farm_id, name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Esta variedad ya está registrada en el fundo.") from exc
    if variety_id is None:
        raise HTTPException(404, "Fundo no encontrado.")
    return {"id": variety_id, "name": name}


@farms_router.patch("/{farm_id}/varieties/{variety_id}")
def edit_variety(farm_id: int, variety_id: int, body: FarmVariety):
    name = body.clean_name()
    try:
        updated = db.update_farm_variety(farm_id, variety_id, name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Esta variedad ya está registrada en el fundo.") from exc
    if not updated:
        raise HTTPException(404, "Variedad no encontrada en este fundo.")
    return {"id": variety_id, "name": name}


@farms_router.put("/module")
def assign_module(body: FarmAssignment):
    module = body.module.strip().upper()
    if not db.assign_farm(module, body.farm_id):
        raise HTTPException(404, "No se encontró el módulo o el fundo.")
    return {"module": module, "farm_id": body.farm_id}


class StationIn(BaseModel):
    module: str = Field(max_length=60)
    station: str = Field(max_length=60)

    def codes(self):
        module, station = self.module.strip().upper(), self.station.strip().upper()
        if not module or not station or max(len(module), len(station)) > 60:
            raise HTTPException(422, "Indica el módulo y la caseta (hasta 60 caracteres por campo).")
        return module, station


class ChangeStation(StationIn):
    active: bool


@router.get("")
def list_stations(include_inactive: bool = False, include_farm: bool = False, user=Depends(auth.current_user)):
    if include_inactive:
        auth.require_admin(user)
    return db.list_stations(include_inactive, include_farm=include_farm)


@router.post("", status_code=201)
def add_station(body: StationIn, _=Depends(auth.require_admin)):
    module, station = body.codes()
    try:
        db.create_station(module, station)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Esta caseta ya existe en el módulo.") from exc
    return {"module": module, "station": station, "active": True}


@router.patch("")
def change_station(body: ChangeStation, _=Depends(auth.require_admin)):
    module, station = body.codes()
    if not db.set_station_active(module, station, body.active):
        raise HTTPException(404, "Caseta no encontrada.")
    return {"module": module, "station": station, "active": body.active}
