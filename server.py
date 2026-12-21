from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import json, os, urllib.request, urllib.parse, urllib.error

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВСТАВЬ_НОВЫЙ_ТОКЕН_СЮДА")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "1081322518"))

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
TABLE = "products"

DEFAULT_PRODUCTS = [
    {"id": 1, "name": "Пример товара", "price": 500, "image": "https://via.placeholder.com/150"}
]

def _sb_request(method: str, path: str, payload=None, prefer: str | None = None):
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
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else None

def load_db():
    rows = _sb_request("GET", f"{TABLE}?select=id,name,price,image&order=id.asc")
    return rows if rows else DEFAULT_PRODUCTS

@app.get("/products")
def get_products():
    try:
        return load_db()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка базы: {e}")

@app.post("/products")
def add_product(item: dict):
    if item.get("admin_id") != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Нет доступа")
    try:
        rows = _sb_request("GET", f"{TABLE}?select=id&order=id.desc&limit=1")
        new_id = (rows[0]["id"] + 1) if rows else 1
        new_row = {
            "id": new_id,
            "name": item["name"],
            "price": item["price"],
            "image": item["image"],
        }
        _sb_request("POST", TABLE, payload=new_row, prefer="return=minimal")
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить товар: {e}")

@app.delete("/products/{pid}")
def delete_product(pid: int, admin_id: int):
    if admin_id != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Нет доступа")
    try:
        q = urllib.parse.quote(str(pid))
        _sb_request("DELETE", f"{TABLE}?id=eq.{q}", prefer="return=minimal")
        return {"ok": True}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось удалить товар: {e}")

@app.post("/order")
def create_order(data: dict):
    u = data.get("user", {})
    uid = u.get("id", "")
    username = f"@{u['username']}" if u.get("username") else "без username"
    name = u.get("first_name", "Покупатель")

    text = (
        f"🛒 Новый заказ!\n"
        f"Товар: {data['product']}\n"
        f"Цена: {data['price']} ₽\n"
        f"Клиент: {name} ({username})\n"
        f"Написать: tg://user?id={uid}"
    )
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    req_data = json.dumps({"chat_id": ADMIN_ID, "text": text}).encode("utf-8")
    req = urllib.request.Request(url, data=req_data, headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=15)
    return {"ok": True}
