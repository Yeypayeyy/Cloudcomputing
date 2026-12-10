import hmac
import os
import re
import socket
import sqlite3
import uuid
from datetime import datetime, timezone
from urllib.parse import unquote, urlparse

from flask import Flask, g, jsonify, request

# DATABASE_URL set (mysql://user:pass@rds-host:3306/inventory) -> MySQL on Amazon RDS.
# Not set -> SQLite file at DB_PATH (local dev and tests).
DATABASE_URL = os.environ.get("DATABASE_URL", "")
DB_PATH = os.environ.get("DB_PATH", "/data/inventory.db")
API_KEY = os.environ.get("API_KEY", "")
FIELDS = ("name", "sku", "category", "quantity", "location")
REQUIRED = ("name", "sku", "quantity")

if DATABASE_URL:
    import pymysql

    IntegrityError, DBUnavailable = pymysql.IntegrityError, pymysql.OperationalError
else:
    IntegrityError, DBUnavailable = sqlite3.IntegrityError, sqlite3.OperationalError

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024  # reject request bodies over 16 KB


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    if DATABASE_URL:
        u = urlparse(DATABASE_URL)
        return pymysql.connect(
            host=u.hostname,
            port=u.port or 3306,
            user=unquote(u.username),
            password=unquote(u.password or ""),
            database=u.path.lstrip("/"),
            cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5,
            # ANSI_QUOTES lets MySQL read "itemId" as a column name, same as SQLite.
            init_command="SET SESSION sql_mode = CONCAT(@@SESSION.sql_mode, ',ANSI_QUOTES')",
        )
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def sql(query):
    """Queries are written with SQLite placeholders (? and :name); translate them for PyMySQL."""
    if not DATABASE_URL:
        return query
    return re.sub(r":(\w+)", r"%(\1)s", query).replace("?", "%s")


def db():
    # ponytail: one connection per request, add a pool if traffic grows
    if "db" not in g:
        g.db = connect()
    return g.db


def q(query, params=()):
    cur = db().cursor()
    cur.execute(sql(query), params)
    return cur


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn:
        conn.close()


def init_db():
    if not DATABASE_URL:
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = connect()
    try:
        # VARCHAR instead of TEXT: MySQL cannot index or default a TEXT column.
        conn.cursor().execute(
            """CREATE TABLE IF NOT EXISTS items (
                "itemId" VARCHAR(36) PRIMARY KEY,
                "name" VARCHAR(255) NOT NULL,
                "sku" VARCHAR(100) NOT NULL UNIQUE,
                "category" VARCHAR(100) NOT NULL DEFAULT '',
                "quantity" INTEGER NOT NULL CHECK ("quantity" >= 0),
                "location" VARCHAR(255) NOT NULL DEFAULT '',
                "createdAt" VARCHAR(32) NOT NULL,
                "updatedAt" VARCHAR(32) NOT NULL)"""
        )
        conn.commit()
    finally:
        conn.close()


def validate(body, partial=False):
    if not isinstance(body, dict):
        return "Body must be a JSON object"
    if not partial:
        missing = [f for f in REQUIRED if body.get(f) in (None, "")]
        if missing:
            return f"Missing required field(s): {', '.join(missing)}"
    if "quantity" in body:
        q = body["quantity"]
        if not isinstance(q, int) or isinstance(q, bool) or q < 0:
            return "quantity must be an integer >= 0"
    for f in ("name", "sku", "category", "location"):
        if f in body and not isinstance(body[f], str):
            return f"{f} must be a string"
    return None


def get_item(item_id):
    row = q('SELECT * FROM items WHERE "itemId" = ?', (item_id,)).fetchone()
    return dict(row) if row else None


def not_found(item_id):
    return jsonify(message=f"Item {item_id} not found"), 404


@app.errorhandler(DBUnavailable)
def db_unavailable(_exc):
    # RDS unreachable: clear JSON 503 so clients know to retry, instead of an HTML 500.
    return jsonify(message="Database unavailable, please retry"), 503


@app.before_request
def require_api_key():
    # Reads stay public; anything that changes data needs the X-API-Key header.
    if API_KEY and request.method in ("POST", "PUT", "DELETE"):
        if not hmac.compare_digest(request.headers.get("X-API-Key", ""), API_KEY):
            return jsonify(message="Missing or invalid API key"), 401


@app.get("/health")
def health():
    info = {
        "service": "inventory-service",
        "database": "mysql-rds" if DATABASE_URL else "sqlite",
        "host": socket.gethostname(),
    }
    try:
        q("SELECT 1").fetchone()
    except Exception as exc:
        return jsonify(status="degraded", error=type(exc).__name__, **info), 503
    return jsonify(status="ok", **info)


@app.post("/items")
def create_item():
    body = request.get_json(silent=True)
    err = validate(body)
    if err:
        return jsonify(message=err), 400
    ts = now()
    item = {
        "itemId": str(uuid.uuid4()),
        "name": body["name"],
        "sku": body["sku"],
        "category": body.get("category", ""),
        "quantity": body["quantity"],
        "location": body.get("location", ""),
        "createdAt": ts,
        "updatedAt": ts,
    }
    try:
        q("INSERT INTO items VALUES (:itemId,:name,:sku,:category,:quantity,:location,:createdAt,:updatedAt)", item)
        db().commit()
    except IntegrityError:
        db().rollback()
        return jsonify(message=f"SKU {body['sku']} already exists"), 409
    return jsonify(item), 201


@app.get("/items")
def list_items():
    rows = q('SELECT * FROM items ORDER BY "createdAt"').fetchall()
    items = [dict(r) for r in rows]
    return jsonify(count=len(items), items=items)


@app.get("/items/<item_id>")
def read_item(item_id):
    item = get_item(item_id)
    return jsonify(item) if item else not_found(item_id)


@app.put("/items/<item_id>")
def update_item(item_id):
    item = get_item(item_id)
    if not item:
        return not_found(item_id)
    body = request.get_json(silent=True)
    err = validate(body, partial=True)
    if err:
        return jsonify(message=err), 400
    item.update({k: body[k] for k in FIELDS if k in body})
    item["updatedAt"] = now()
    try:
        q(
            'UPDATE items SET "name"=:name, "sku"=:sku, "category"=:category, "quantity"=:quantity, '
            '"location"=:location, "updatedAt"=:updatedAt WHERE "itemId"=:itemId',
            item,
        )
        db().commit()
    except IntegrityError:
        db().rollback()
        return jsonify(message=f"SKU {body['sku']} already exists"), 409
    return jsonify(item)


@app.delete("/items/<item_id>")
def delete_item(item_id):
    if not get_item(item_id):
        return not_found(item_id)
    q('DELETE FROM items WHERE "itemId" = ?', (item_id,))
    db().commit()
    return jsonify(message=f"Item {item_id} deleted")


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
