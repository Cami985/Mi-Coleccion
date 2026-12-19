"""Weekly backup of the Supabase data (run by .github/workflows/copia.yml).

Saves every row of profiles, docs (cards, prices, history) and games (the other site), the list of accounts
(id, email and dates only: Supabase never gives out passwords) and every file of the img bucket (card
pictures, including the photos users upload, which exist nowhere else).
The result is a folder (datos.json + imagenes/); the workflow packs and encrypts it with BACKUP_PASSWORD
before keeping it, because the repository is public.

Env: SUPABASE_URL, SUPABASE_SECRET_KEY.  Usage: python scripts/copia.py OUT_DIR
"""
import json, os, sys, urllib.request, urllib.error, urllib.parse
from pathlib import Path
from datetime import datetime, timezone

URL = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SECRET_KEY"]
H = {"apikey": KEY, "Content-Type": "application/json"}
if not KEY.startswith("sb_"):
    H["Authorization"] = "Bearer " + KEY  # legacy JWT keys


def call(method, path, body=None, extra=None):
    req = urllib.request.Request(URL + path, method=method, headers={**H, **(extra or {})},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path}: {e.code} {e.read()[:300]!r}")


def table(name, order):
    rows, size = [], 1000
    while True:
        part = call("GET", f"/rest/v1/{name}?select=*&order={order}", extra={"Range": f"{len(rows)}-{len(rows) + size - 1}"})
        rows += part
        if len(part) < size:
            return rows


def accounts():
    out, page = [], 1
    while True:
        users = call("GET", f"/auth/v1/admin/users?page={page}&per_page=1000").get("users", [])
        out += [{k: u.get(k) for k in ("id", "email", "created_at", "email_confirmed_at", "last_sign_in_at")} for u in users]
        if len(users) < 1000:
            return out
        page += 1


def files(bucket, prefix=""):
    out, offset, size = [], 0, 1000
    while True:  # Storage caps each page, so walk it with offset
        page = call("POST", f"/storage/v1/object/list/{bucket}",
                    {"prefix": prefix, "limit": size, "offset": offset, "sortBy": {"column": "name", "order": "asc"}}) or []
        for item in page:
            path = f"{prefix}{item['name']}"
            if item.get("id") is None:  # folder
                out += files(bucket, path + "/")
            else:
                out.append({"path": path, "size": (item.get("metadata") or {}).get("size")})
        if len(page) < size:
            return out
        offset += size


copia = {
    "fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "proyecto": URL,
    "tablas": {"profiles": table("profiles", "user_id"), "docs": table("docs", "user_id,coll,id"), "games": table("games", "id")},
    "cuentas": accounts(),
    "imagenes": files("img"),
}
out = Path(sys.argv[1])
(out / "imagenes").mkdir(parents=True, exist_ok=True)
(out / "datos.json").write_text(json.dumps(copia, ensure_ascii=False), encoding="utf8")
for f in copia["imagenes"]:
    base = (out / "imagenes").resolve()
    dest = (base / f["path"]).resolve()
    if not dest.is_relative_to(base):
        continue  # never write outside the folder
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(f"{URL}/storage/v1/object/img/{urllib.parse.quote(f['path'])}", headers=H)
    with urllib.request.urlopen(req, timeout=120) as r:
        dest.write_bytes(r.read())
print("Copia: " + ", ".join(f"{k} {len(v)} filas" for k, v in copia["tablas"].items())
      + f", {len(copia['cuentas'])} cuentas, {len(copia['imagenes'])} imágenes")
