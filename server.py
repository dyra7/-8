import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any
from urllib.parse import parse_qsl

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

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
ADMIN_ID_ENV = os.getenv("ADMIN_ID", "").strip()
ADMIN_ID = int(ADMIN_ID_ENV) if ADMIN_ID_ENV.isdigit() else 1081322518
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "").strip() or str(ADMIN_ID)

CURRENT_THEME = "winter"
ALLOWED_THEMES = ("winter", "base", "promo")
ALLOWED_WAREHOUSES = ("Пнз", "Срдб")


class ProductIn(BaseModel):
    name: str
    price: int
    image: str = ""
    warehouse: str = "Пнз"
    stock: int = 10
    admin_id: int | None = None


class ProductPatchIn(BaseModel):
    name: str | None = None
    price: int | None = None
    stock: int | None = None
    warehouse: str | None = None
    admin_id: int | None = None


class OrderItemIn(BaseModel):
    id: int | None = None
    name: str
    price: int
    qty: int = 1
    warehouse: str = "Пнз"


class OrderIn(BaseModel):
    product: str | None = None
    price: int | None = None
    warehouse: str = "Пнз"
    items: list[OrderItemIn] = []
    user: dict[str, Any] = {}


class ThemePatchIn(BaseModel):
    theme: str


class ReportIn(BaseModel):
    message: str
    warehouse: str = "Пнз"
    theme: str = "winter"
    search: str = ""
    cart_count: int = 0


def verify_telegram_init_data(init_data: str, max_age_sec: int = 86400) -> dict[str, Any]:
    if not BOT_TOKEN:
        raise HTTPException(status_code=500, detail="Missing BOT_TOKEN on server")
    if not init_data:
        raise HTTPException(status_code=401, detail="Missing Telegram initData")

    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="Missing hash")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        raise HTTPException(status_code=403, detail="Invalid initData signature")

    auth_date = int(pairs.get("auth_date", "0") or 0)
    if auth_date <= 0 or (time.time() - auth_date) > max_age_sec:
        raise HTTPException(status_code=401, detail="initData expired")

    raw_user = pairs.get("user")
    if not raw_user:
        raise HTTPException(status_code=401, detail="Missing user in initData")

    try:
        user_data = json.loads(raw_user)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid user JSON")

    if not isinstance(user_data, dict) or "id" not in user_data:
        raise HTTPException(status_code=401, detail="Invalid user data")
    return user_data


def get_tg_user(x_tg_init_data: str = Header(default="")) -> dict[str, Any]:
    return verify_telegram_init_data(x_tg_init_data)


def require_admin(tg_user: dict[str, Any] = Depends(get_tg_user)) -> dict[str, Any]:
    if int(tg_user.get("id", 0)) != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Forbidden")
    return tg_user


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


def send_telegram_message(text: str):
    if not BOT_TOKEN:
        raise HTTPException(status_code=500, detail="Missing BOT_TOKEN on server")

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": ADMIN_CHAT_ID,
        "text": text,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise HTTPException(status_code=500, detail=f"Telegram HTTP {e.code}: {err_body}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Telegram error: {e}")


@app.get("/")
def root():
    return {"status": "ok"}


@app.get("/config/theme")
def get_theme(_: dict[str, Any] = Depends(get_tg_user)):
    return {"theme": CURRENT_THEME}


@app.patch("/config/theme")
def set_theme(item: ThemePatchIn, _: dict[str, Any] = Depends(require_admin)):
    global CURRENT_THEME
    if item.theme not in ALLOWED_THEMES:
        raise HTTPException(status_code=400, detail="Invalid theme")
    CURRENT_THEME = item.theme
    return {"theme": CURRENT_THEME}


@app.get("/products")
def get_products(_: dict[str, Any] = Depends(get_tg_user)):
    return sb_request("GET", "products?select=*&order=id.desc")


@app.post("/products")
def create_product(item: ProductIn, _: dict[str, Any] = Depends(require_admin)):
    warehouse = item.warehouse if item.warehouse in ALLOWED_WAREHOUSES else "Пнз"
    stock_val = max(0, int(item.stock))
    new_id = int(time.time() * 1000)
    row = {
        "id": new_id,
        "name": item.name,
        "price": item.price,
        "image": item.image,
        "warehouse": warehouse,
        "stock": stock_val,
    }
    rows = sb_request("POST", "products", row)
    return rows[0] if isinstance(rows, list) and rows else row


@app.patch("/products/{prod_id}")
def patch_product(prod_id: int, item: ProductPatchIn, _: dict[str, Any] = Depends(require_admin)):
    update_data: dict[str, Any] = {}
    if item.name is not None:
        cleaned_name = item.name.strip()
        if not cleaned_name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        update_data["name"] = cleaned_name
    if item.price is not None:
        update_data["price"] = max(0, int(item.price))
    if item.stock is not None:
        update_data["stock"] = max(0, int(item.stock))
    if item.warehouse is not None:
        if item.warehouse not in ALLOWED_WAREHOUSES:
            raise HTTPException(status_code=400, detail="Invalid warehouse")
        update_data["warehouse"] = item.warehouse

    if not update_data:
        raise HTTPException(status_code=400, detail="Nothing to update")

    q = f"products?id=eq.{urllib.parse.quote(str(prod_id))}"
    rows = sb_request("PATCH", q, update_data)
    if not rows:
        raise HTTPException(status_code=404, detail="Product not found")
    return rows[0] if isinstance(rows, list) else rows


@app.post("/products/delete")
def delete_product(payload: dict[str, Any], _: dict[str, Any] = Depends(require_admin)):
    prod_id = payload.get("id")
    if prod_id is None:
        raise HTTPException(status_code=400, detail="Missing id")
    q = f"products?id=eq.{urllib.parse.quote(str(prod_id))}"
    return sb_request("DELETE", q)


@app.post("/order")
def create_order(item: OrderIn, tg_user: dict[str, Any] = Depends(get_tg_user)):
    username = (
        f"@{tg_user['username']}"
        if tg_user.get("username")
        else (tg_user.get("first_name") or "без имени")
    )
    user_id = tg_user.get("id", "unknown")

    if item.items:
        updated_stock: list[tuple[int, int]] = []
        for p in item.items:
            qty = max(1, int(p.qty))
            if p.id is not None:
                q = f"products?id=eq.{urllib.parse.quote(str(p.id))}&select=id,name,stock"
                rows = sb_request("GET", q)
                if not rows:
                    raise HTTPException(status_code=404, detail=f"Товар не найден: {p.name}")
                current_stock = int(rows[0].get("stock") or 0)
                if current_stock < qty:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Недостаточно остатка для «{p.name}» (доступно {current_stock} шт.)",
                    )
                updated_stock.append((int(p.id), current_stock - qty))

        for prod_id, next_stock in updated_stock:
            patch_q = f"products?id=eq.{urllib.parse.quote(str(prod_id))}"
            sb_request("PATCH", patch_q, {"stock": next_stock})

        lines = []
        total = 0
        for p in item.items:
            line_sum = p.price * p.qty
            total += line_sum
            lines.append(f"• {p.name} [{p.warehouse}] × {p.qty} = {line_sum} ₽")
        text = (
            "Новый заказ (корзина)\n"
            + "\n".join(lines)
            + f"\nИтого: {total} ₽\n"
            f"Клиент: {username} (id: {user_id})"
        )
    else:
        text = (
            "Новый заказ\n"
            f"Товар: {item.product}\n"
            f"Цена: {item.price} ₽\n"
            f"Склад: {item.warehouse}\n"
            f"Клиент: {username} (id: {user_id})"
        )

    send_telegram_message(text)
    return {"status": "ok"}


@app.post("/report")
def create_report(item: ReportIn, tg_user: dict[str, Any] = Depends(get_tg_user)):
    msg = (item.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Empty message")

    username = (
        f"@{tg_user['username']}"
        if tg_user.get("username")
        else (tg_user.get("first_name") or "без имени")
    )
    user_id = tg_user.get("id", "unknown")
    text = (
        "Обращение в поддержку MfD TWA\n"
        f"Клиент: {username} (id: {user_id})\n"
        f"Склад: {item.warehouse} | Тема: {item.theme}\n"
        + (f"Поиск: {item.search}\n" if item.search else "")
        + f"В корзине: {item.cart_count} шт.\n"
        f"Сообщение: {msg}"
    )
    send_telegram_message(text)
    return {"status": "ok"}
