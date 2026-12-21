from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import json, os, urllib.request

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВСТАВЬ_НОВЫЙ_ТОКЕН_СЮДА")
ADMIN_ID = 1081322518
DB_FILE = "products.json"

def load_db():
    if not os.path.exists(DB_FILE):
        return [{"id": 1, "name": "Пример товара", "price": 500, "image": "https://via.placeholder.com/150"}]
    with open(DB_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

@app.get("/products")
def get_products():
    return load_db()

@app.post("/products")
def add_product(item: dict):
    if item.get("admin_id") != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Нет доступа")
    db = load_db()
    new_id = max([x["id"] for x in db], default=0) + 1
    db.append({"id": new_id, "name": item["name"], "price": item["price"], "image": item["image"]})
    save_db(db)
    return {"ok": True}

@app.delete("/products/{pid}")
def delete_product(pid: int, admin_id: int):
    if admin_id != ADMIN_ID:
        raise HTTPException(status_code=403, detail="Нет доступа")
    db = [x for x in load_db() if x["id"] != pid]
    save_db(db)
    return {"ok": True}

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
    urllib.request.urlopen(req)
    return {"ok": True}