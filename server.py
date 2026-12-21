import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
TABLE = "products"

DEFAULT_PRODUCTS = [
    {
        "id": 1,
        "name": "Пример товара",
        "price": 500,
        "image": "https://via.placeholder.com/150",
    }
]


class ProductIn(BaseModel):
    admin_id: int
    name: str
    price: int
    image: str


class DeleteProductIn(BaseModel):
    admin_id: int
    id: int


def _sb_request(
    method: str,
    path: str,
    payload: Any = None,
    prefer: str | None = None,
) -> Any:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("Не заданы SUPABASE_URL или SUPABASE_KEY")

    url = f"{SUPABASE_URL}/rest/v1/{path}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer

    data = (
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None
        else None
    )

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Supabase HTTP {e.code}: {err_body}") from e


def load_db() -> list[dict[str, Any]]:
    rows = _sb_request(
        "GET",
        f"{TABLE}?select=id,name,price,image&order=id.asc",
    )
    return rows if rows else DEFAULT_PRODUCTS


@app.get("/")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/products")
def get_products() -> list[dict[str, Any]]:
    try:
        return load_db()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка базы: {e}") from e


@app.post("/products")
def add_product(item: ProductIn) -> dict[str, Any]:
    if ADMIN_ID and item.admin_id != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Нет доступа")

    try:
        rows = _sb_request(
            "GET",
            f"{TABLE}?select=id&order=id.desc&limit=1",
        )
        new_id = (rows[0]["id"] + 1) if rows else 1
        new_row = {
            "id": new_id,
            "name": item.name.strip(),
            "price": int(item.price),
            "image": item.image.strip(),
        }
        _sb_request("POST", TABLE, payload=new_row, prefer="return=minimal")
        return {"ok": True, "product": new_row}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка записи: {e}") from e
