# Dairy Farm Management — FastAPI full-stack

Server-rendered site (Jinja2) + JSON API + SQLite (swap via `DATABASE_URL`).

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export ADMIN_USER=admin ADMIN_PASSWORD='choose-a-strong-one'
uvicorn app.main:app --reload
```
- Site:        http://127.0.0.1:8000
- Admin:       http://127.0.0.1:8000/admin  (HTTP Basic auth)
- API docs:    http://127.0.0.1:8000/docs

## Endpoints
| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/` | – | Home page (products from DB) |
| GET | `/api/products` | – | List products |
| POST | `/api/inquiries` | – | Order/enquiry: `items:[{product_id, quantity}]`; total is calculated server-side |
| GET | `/admin` | Basic | Inquiry dashboard |
| GET | `/api/admin/inquiries` | Basic | All inquiries (JSON) |
| PATCH | `/api/admin/inquiries/{id}` | Basic | Toggle handled |
| PATCH | `/api/admin/products/{id}` | Basic | Change price / availability (unit is locked) |
| DELETE | `/api/admin/inquiries/{id}` | Basic | Delete |

## Email alerts
Every new inquiry is emailed to `NOTIFY_EMAIL` (default rahuulkuumar620@gmail.com).
Set `SMTP_USER` and `SMTP_PASSWORD` (a Gmail **App Password**: Google Account → Security →
2-Step Verification → App passwords). Without them the site works, emails are just skipped.
Some free hosts block SMTP ports; if mails don't arrive there, use an HTTP mail API instead.

## Time zone
Times are stored in UTC and shown in Indian time (IST) on the admin page.

## Test
`pytest tests.py`

## Deploy
Netlify only hosts static files, so deploy this on Render, Railway, Fly.io, or any VPS
(use the included Dockerfile). Use Postgres in production by setting `DATABASE_URL`
and adding `psycopg[binary]` to requirements.
