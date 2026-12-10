"""Run: python -m pytest inventory-service  (or: python inventory-service/test_app.py)"""
import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["API_KEY"] = "test-key"

from app import app  # noqa: E402


def test_crud_flow():
    c = app.test_client()
    c.environ_base["HTTP_X_API_KEY"] = "test-key"
    assert c.get("/health").get_json()["status"] == "ok"
    anon = app.test_client()
    assert anon.post("/items", json={"name": "X", "sku": "Z", "quantity": 1}).status_code == 401
    assert anon.get("/items").status_code == 200

    assert c.post("/items", json={"name": "Laptop"}).status_code == 400
    assert c.post("/items", json={"name": "X", "sku": "A", "quantity": -1}).status_code == 400

    r = c.post("/items", json={"name": "Laptop Asus", "sku": "LPT-001", "quantity": 5, "location": "Gudang A"})
    assert r.status_code == 201
    item_id = r.get_json()["itemId"]
    assert c.post("/items", json={"name": "Dup", "sku": "LPT-001", "quantity": 1}).status_code == 409

    assert c.get("/items").get_json()["count"] == 1
    assert c.get(f"/items/{item_id}").get_json()["sku"] == "LPT-001"

    r = c.put(f"/items/{item_id}", json={"quantity": 3})
    assert r.status_code == 200 and r.get_json()["quantity"] == 3

    assert c.delete(f"/items/{item_id}").status_code == 200
    assert c.get(f"/items/{item_id}").status_code == 404


    import app as appmod
    good = appmod.DB_PATH
    appmod.DB_PATH = "/nonexistent-dir/x.db"  # simulate the database being unreachable
    r = c.get("/items")
    assert r.status_code == 503 and "unavailable" in r.get_json()["message"]
    assert c.get("/health").status_code == 503
    appmod.DB_PATH = good


if __name__ == "__main__":
    test_crud_flow()
    print("OK")
