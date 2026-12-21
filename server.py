import os
from typing import Any
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import urllib.request
import urllib.parse
import urllib.error
import json

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
ADMIN_ID = os.getenv("ADMIN_ID", "").strip()


class ProductIn(BaseModel):
    name: str
    price: int
    image: str = ""
    admin_id: int | None = None


def sb_request(method: str, path_and_query: str, payload: dict[str, Any] | None = None):
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise HTTPException(status_code=500, detail="Missing SUPABASE_URL or SUPABASE_KEY")

    base = SUPABASE_URL
    if base.endswith("/rest/v1"):
        base = base[: -len("/rest/v1")]

    clean_path = path_and_query.lstrip("/")
    if not clean_path.startswith("rest/v1/"):
        clean_path = f"rest/v1/{clean_path}"

    url = f"{base}/{clean_path}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else []
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=500, detail=f"Supabase HTTP {e.code}: {err_body}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/")
def root():
    return {"status": "ok"}


@app.get("/products")
def get_products():
    return sb_request("GET", "products?select=*&order=id.desc")


@app.post("/products")
def create_product(item: ProductIn):
    if ADMIN_ID and item.admin_id is not None and str(item.admin_id) != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Forbidden")

    new_id = int(__import__("time").time() * 1000)
    row = {
        "id": new_id,
        "name": item.name,
        "price": item.price,
        "image": item.image,
    }
    rows = sb_request("POST", "products", row)
    return rows[0] if isinstance(rows, list) and rows else row


@app.post("/products/delete")
def delete_product(payload: dict[str, Any]):
    prod_id = payload.get("id")
    if prod_id is None:
        raise HTTPException(status_code=400, detail="Missing id")
    q = f"products?id=eq.{urllib.parse.quote(str(prod_id))}"
    return sb_request("DELETE", q)
