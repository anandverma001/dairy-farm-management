import os
os.environ["DATABASE_URL"] = "sqlite:///./test.db"
from fastapi.testclient import TestClient
import app.main as m
from app.main import app

SENT = []
m.send_inquiry_email = lambda inq: SENT.append(inq)  # don't really send mail in tests

AUTH = ("admin", "change-me-please")


def test_flow():
    with TestClient(app) as c:
        page = c.get("/").text
        assert "Cow Milk" in page and "₹70" in page
        prods = c.get("/api/products").json()
        assert len(prods) == 5
        milk = next(p for p in prods if p["name"] == "Cow Milk")
        ghee = next(p for p in prods if p["name"] == "Ghee")

        # nothing selected and no message -> rejected
        assert c.post("/api/inquiries", json={"name": "Ravi", "phone": "9876543210"}).status_code == 422
        # bad phone
        assert c.post("/api/inquiries", json={"name": "Ravi", "phone": "12", "message": "hi"}).status_code == 422
        # bad quantity
        bad = c.post("/api/inquiries", json={"name": "Ravi", "phone": "9876543210",
                     "items": [{"product_id": milk["id"], "quantity": 0}]})
        assert bad.status_code == 422

        # valid order, client cannot set price
        ok = c.post("/api/inquiries", json={
            "name": "Ravi Kumar", "phone": "+91 98765 43210", "email": "",
            "items": [{"product_id": milk["id"], "quantity": 2},
                      {"product_id": ghee["id"], "quantity": 0.5}]})
        assert ok.status_code == 201, ok.text
        assert ok.json()["total"] == 2 * 70 + 0.5 * 900
        # owner notification was triggered with the order details
        assert len(SENT) == 1 and SENT[0]["name"] == "Ravi Kumar" and SENT[0]["total"] == 590

        assert c.get("/admin").status_code == 401
        rows = c.get("/api/admin/inquiries", auth=AUTH).json()
        assert rows[0]["total"] == 590 and len(rows[0]["items"]) == 2
        assert "Cow Milk × 2 litre" in rows[0]["product"]

        # admin changes price -> new orders use it, old ones keep the snapshot
        # even if a client tries to send a new unit, it is ignored
        r = c.patch(f"/api/admin/products/{milk['id']}", auth=AUTH,
                    json={"price": 80, "unit": "gallon", "is_available": True})
        assert r.status_code == 200 and r.json()["unit"] == "litre"
        o2 = c.post("/api/inquiries", json={"name": "Asha", "phone": "9123456780",
                    "items": [{"product_id": milk["id"], "quantity": 1}]})
        assert o2.json()["total"] == 80

        # unavailable products can't be ordered
        c.patch(f"/api/admin/products/{ghee['id']}", auth=AUTH,
                json={"price": 900, "is_available": False})
        o3 = c.post("/api/inquiries", json={"name": "Asha", "phone": "9123456780",
                    "items": [{"product_id": ghee["id"], "quantity": 1}]})
        assert o3.status_code == 422

        html = c.get("/admin", auth=AUTH).text
        assert "Ravi Kumar" in html and "Products" in html
        assert 'name="unit"' not in html  # unit is no longer editable
        assert "IST" in html
    os.remove("test.db")
