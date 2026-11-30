import os
import secrets
from contextlib import asynccontextmanager
from datetime import timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from . import models, schemas
from .database import Base, SessionLocal, engine, get_db
from .notify import send_inquiry_email

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def inr(value) -> str:
    """12 -> '12', 12.5 -> '12.50', 1500 -> '1,500'"""
    value = float(value or 0)
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}"


def qty(value) -> str:
    return f"{float(value):g}"


IST = ZoneInfo("Asia/Kolkata")


def to_ist(dt):
    """Stored times are UTC (SQLite returns them without tzinfo); show Indian time."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def ist(dt, fmt="%d %b %Y, %I:%M %p") -> str:
    return to_ist(dt).strftime(fmt) if dt else ""


templates.env.filters["inr"] = inr
templates.env.filters["qty"] = qty
templates.env.filters["ist"] = ist

# name, description, placeholder price (Rs), unit  -> edit real prices at /admin
SEED_PRODUCTS = [
    ("Cow Milk", "Full-cream, unhomogenised milk from grass-fed cows, chilled within the hour it's drawn.", 70, "litre"),
    ("Curd (Dahi)", "Set the old way in clay pots overnight, thick enough to hold a spoon upright.", 100, "kg"),
    ("Ghee", "Slow-simmered from cultured cream in small batches until it turns deep gold and fragrant.", 900, "kg"),
    ("Buttermilk (Chaas)", "Churned fresh each morning, lightly spiced with cumin and curry leaf — nothing bottled.", 30, "litre"),
    ("Paneer", "Pressed the same day it's curdled, so it stays soft enough to fall apart in a curry.", 400, "kg"),
]
DEFAULTS = {n: (p, u) for n, _, p, u in SEED_PRODUCTS}


def migrate():
    """Add new columns to a database created by the previous version."""
    insp = inspect(engine)
    pcols = {c["name"] for c in insp.get_columns("products")}
    icols = {c["name"] for c in insp.get_columns("inquiries")}
    with engine.begin() as conn:
        if "price" not in pcols:
            conn.execute(text("ALTER TABLE products ADD COLUMN price FLOAT NOT NULL DEFAULT 0"))
        if "unit" not in pcols:
            conn.execute(text("ALTER TABLE products ADD COLUMN unit VARCHAR(30) NOT NULL DEFAULT 'unit'"))
        if "items" not in icols:
            conn.execute(text("ALTER TABLE inquiries ADD COLUMN items JSON"))
        if "total" not in icols:
            conn.execute(text("ALTER TABLE inquiries ADD COLUMN total FLOAT NOT NULL DEFAULT 0"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    migrate()
    with SessionLocal() as db:
        if not db.scalar(select(models.Product).limit(1)):
            db.add_all(
                models.Product(name=n, description=d, price=p, unit=u, sort_order=i)
                for i, (n, d, p, u) in enumerate(SEED_PRODUCTS)
            )
        else:  # products migrated from the old version have price 0: fill defaults
            for prod in db.scalars(select(models.Product).where(models.Product.price == 0)):
                if prod.name in DEFAULTS:
                    prod.price, prod.unit = DEFAULTS[prod.name]
        db.commit()
    yield


app = FastAPI(title="Dairy Farm Management", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

security = HTTPBasic()


def require_admin(creds: HTTPBasicCredentials = Depends(security)):
    user = os.getenv("ADMIN_USER", "admin")
    password = os.getenv("ADMIN_PASSWORD", "change-me-please")
    ok = secrets.compare_digest(creds.username.encode(), user.encode()) and \
         secrets.compare_digest(creds.password.encode(), password.encode())
    if not ok:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


def list_products(db: Session, only_available: bool = True):
    q = select(models.Product).order_by(models.Product.sort_order, models.Product.id)
    if only_available:
        q = q.where(models.Product.is_available.is_(True))
    return db.scalars(q).all()


# ---------- Public pages ----------
@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(request, "index.html", {"products": list_products(db)})


# ---------- Public API ----------
@app.get("/api/products", response_model=list[schemas.ProductOut])
def get_products(db: Session = Depends(get_db)):
    return list_products(db)


@app.post("/api/inquiries", status_code=201)
def create_inquiry(data: schemas.InquiryCreate, background_tasks: BackgroundTasks,
                   db: Session = Depends(get_db)):
    catalog = {p.id: p for p in list_products(db)}
    snapshot, total = [], 0.0
    for it in data.items:
        prod = catalog.get(it.product_id)
        if not prod:
            raise HTTPException(422, "One of the selected products is no longer available")
        subtotal = round(prod.price * it.quantity, 2)  # price always taken from the DB
        total += subtotal
        snapshot.append({"name": prod.name, "unit": prod.unit, "price": prod.price,
                         "quantity": it.quantity, "subtotal": subtotal})
    summary = ", ".join(f"{s['name']} × {s['quantity']:g} {s['unit']}" for s in snapshot) or "General enquiry"
    inquiry = models.Inquiry(
        name=data.name, phone=data.phone, email=data.email, message=data.message,
        product=summary[:300], items=snapshot, total=round(total, 2),
    )
    db.add(inquiry)
    db.commit()
    db.refresh(inquiry)
    # email the owner in the background so the customer's response is not delayed
    background_tasks.add_task(send_inquiry_email, {
        "name": inquiry.name, "phone": inquiry.phone, "email": inquiry.email,
        "product": inquiry.product, "total": inquiry.total, "message": inquiry.message,
        "received_at": ist(inquiry.created_at, "%d %b %Y, %I:%M %p IST"),
    })
    return {"ok": True, "total": round(total, 2),
            "message": "Thank you! We'll get back to you the same day."}


# ---------- Admin ----------
@app.get("/admin", response_class=HTMLResponse, dependencies=[Depends(require_admin)])
def admin_page(request: Request, db: Session = Depends(get_db)):
    inquiries = db.scalars(
        select(models.Inquiry).order_by(models.Inquiry.handled, models.Inquiry.created_at.desc())
    ).all()
    return templates.TemplateResponse(
        request, "admin.html",
        {"inquiries": inquiries, "products": list_products(db, only_available=False)},
    )


@app.get("/api/admin/inquiries", response_model=list[schemas.InquiryOut],
         dependencies=[Depends(require_admin)])
def admin_inquiries(db: Session = Depends(get_db)):
    return db.scalars(select(models.Inquiry).order_by(models.Inquiry.created_at.desc())).all()


@app.patch("/api/admin/inquiries/{inquiry_id}", dependencies=[Depends(require_admin)])
def toggle_handled(inquiry_id: int, db: Session = Depends(get_db)):
    inq = db.get(models.Inquiry, inquiry_id)
    if not inq:
        raise HTTPException(404, "Inquiry not found")
    inq.handled = not inq.handled
    db.commit()
    return {"id": inq.id, "handled": inq.handled}


@app.delete("/api/admin/inquiries/{inquiry_id}", status_code=204,
            dependencies=[Depends(require_admin)])
def delete_inquiry(inquiry_id: int, db: Session = Depends(get_db)):
    inq = db.get(models.Inquiry, inquiry_id)
    if not inq:
        raise HTTPException(404, "Inquiry not found")
    db.delete(inq)
    db.commit()


@app.patch("/api/admin/products/{product_id}", response_model=schemas.ProductOut,
           dependencies=[Depends(require_admin)])
def update_product(product_id: int, data: schemas.ProductUpdate, db: Session = Depends(get_db)):
    prod = db.get(models.Product, product_id)
    if not prod:
        raise HTTPException(404, "Product not found")
    prod.price, prod.is_available = data.price, data.is_available  # unit is locked
    db.commit()
    db.refresh(prod)
    return prod