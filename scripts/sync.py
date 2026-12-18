"""Price every collection stored in Supabase with refresh_prices.py and write the results back.

Env: SUPABASE_URL, SUPABASE_SECRET_KEY (service key: bypasses the row rules), CARDTRADER_TOKEN (optional).
Usage:
  python scripts/sync.py            full run: every card of every user, history point, status
  python scripts/sync.py --new      only cards that have no price yet (cheap; exits early if none)
  python scripts/sync.py --import DIR USER_ID SLUG   one-off: load cards/prices/meta JSON + images from DIR
"""
import json, os, re, sys, tempfile, mimetypes, urllib.request, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import refresh_prices as rp

URL = os.environ["SUPABASE_URL"].rstrip("/")
KEY = os.environ["SUPABASE_SECRET_KEY"]

def api(method, path, body=None, headers=None, raw=None, ctype="application/json"):
    h = {"apikey": KEY, "Content-Type": ctype}
    if not KEY.startswith("sb_"):
        h["Authorization"] = "Bearer " + KEY  # legacy JWT keys
    h.update(headers or {})
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            t = r.read()
            return json.loads(t) if t and r.headers.get("Content-Type", "").startswith("application/json") else None
    except urllib.error.HTTPError as e:
        raise SystemExit(f"{method} {path}: {e.code} {e.read()[:300]!r}")

def docs(user, coll):
    q = urllib.parse.urlencode({"select": "id,data", "user_id": "eq." + user, "coll": "eq." + coll, "limit": "10000"})
    return {r["id"]: r["data"] for r in api("GET", "/rest/v1/docs?" + q)}

def users_with_cards():
    rows = api("GET", "/rest/v1/docs?select=user_id&coll=eq.cards&limit=100000")
    return sorted({r["user_id"] for r in rows})

def put(user, coll, items):
    now = datetime.now(timezone.utc).isoformat()
    rows = [{"user_id": user, "coll": coll, "id": k, "data": v, "updated_at": now} for k, v in items.items()]
    for i in range(0, len(rows), 200):
        api("POST", "/rest/v1/docs?on_conflict=user_id,coll,id", rows[i:i + 200],
            {"Prefer": "resolution=merge-duplicates,return=minimal"})

def drop(user, coll, ids):
    for k in ids:
        q = urllib.parse.urlencode({"user_id": "eq." + user, "coll": "eq." + coll, "id": "eq." + k})
        api("DELETE", "/rest/v1/docs?" + q, headers={"Prefer": "return=minimal"})

def upload(user, card_id, fp):
    ext = Path(fp).suffix.lower() or ".jpg"
    name = f"{user}/{card_id}{ext}"
    ctype = mimetypes.guess_type(fp)[0] or "image/jpeg"
    api("POST", "/storage/v1/object/img/" + name, raw=Path(fp).read_bytes(), ctype=ctype,
        headers={"x-upsert": "true", "cache-control": "max-age=86400"})
    return f"{URL}/storage/v1/object/public/img/{name}?v={int(datetime.now().timestamp())}"

def sig(c):
    """What decides a card's price and picture (not its quantity): a change re-prices it."""
    return "|".join(str(c.get(k) or "") for k in ("name", "setId", "number", "lang", "cmId", "reverse", "game")) + "|" + json.dumps(c.get("est") or {}, sort_keys=True) + (
        "|holo" if c.get("holo") else "")

def price(user, cards, old):
    with tempfile.TemporaryDirectory() as tmp:
        src, dst, ex, imgdir = (os.path.join(tmp, n) for n in ("cards.json", "out.json", "old.json", "imgs"))
        os.mkdir(imgdir)
        json.dump([{"id": k, **v} for k, v in cards.items()], open(src, "w", encoding="utf8"), ensure_ascii=False)
        json.dump(old, open(ex, "w", encoding="utf8"), ensure_ascii=False)
        rp.main(src, dst, ex, imgdir)
        out = json.load(open(dst, encoding="utf8"))
        for cid, doc in out["prices"].items():
            doc["sig"] = sig(cards[cid])
        for cid, fp in out.get("imgs", {}).items():
            if cid in out["prices"]:
                out["prices"][cid]["img"] = upload(user, cid, fp)
        return out

def verify_specials(user, cards, prices):
    """Special cards (added with a Cardmarket ID because they are not in the page's list): when that product exists in
    Cardmarket's official catalogue, give the card its official name and mark it checked (ver), so visitors can see it.
    A made-up ID has no product, so the card stays unchecked, without price, and only its owner sees it."""
    fixed = {}
    for cid, c in cards.items():
        p = prices.get(cid) or {}
        if c.get("special") and not c.get("ver") and p.get("cmName"):
            name = re.sub(r"\s*\[[^\]]*\]\s*$", "", p["cmName"]).strip() or c.get("name")
            fixed[cid] = {**c, "name": name, "ver": True}
            p["sig"] = sig(fixed[cid])
    if fixed:
        put(user, "cards", fixed)
        cards.update(fixed)
        print(f"{user[:8]}: {len(fixed)} carta(s) especial(es) comprobada(s) en Cardmarket")

def today():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    except Exception:
        return datetime.now().date().isoformat()

def full(user):
    cards, old = docs(user, "cards"), docs(user, "prices")
    out = price(user, cards, old)
    verify_specials(user, cards, out["prices"])
    put(user, "prices", out["prices"])
    drop(user, "prices", [k for k in old if k not in cards])
    meta = docs(user, "meta")
    pts = [p for p in (meta.get("history") or {}).get("points", []) if p.get("d") != today()]
    pts.append({"d": today(), "v": out["total_trend"], "n": out["qty"]})
    put(user, "meta", {"history": {"points": sorted(pts, key=lambda p: p["d"])[-400:]},
                       "status": {"at": out["at"], "guide": out["guide"], "ok": out["ok"], "fail": out["fail"], "fx": out.get("fx")}})
    print(f"{user[:8]}: {out['ok']} con precio, {out['fail']} sin precio, total {out['total_trend']}")

def new_only(user):
    cards, old = docs(user, "cards"), docs(user, "prices")
    todo = {k: v for k, v in cards.items() if k not in old or old[k].get("sig") != sig(v)}
    if not todo:
        return False
    out = price(user, todo, {k: old[k] for k in todo if k in old})
    verify_specials(user, todo, out["prices"])
    put(user, "prices", out["prices"])
    print(f"{user[:8]}: {len(todo)} carta(s) nueva(s) con precio")
    return True

def do_import(d, user, slug):
    d = Path(d)
    cards = json.load(open(d / "cards.json", encoding="utf8"))
    prices = json.load(open(d / "prices.json", encoding="utf8"))
    meta = json.load(open(d / "meta.json", encoding="utf8"))
    for cid, p in prices.items():
        img = p.get("img") or ""
        if img.startswith("/_blob/"):
            blob = img.split("/")[-1]
            fs = list((d / "imgs").glob(blob + ".*"))
            if fs:
                p["img"] = upload(user, cid, str(fs[0]))
            else:
                p.pop("img", None)
    for cid, p in prices.items():
        if cid in cards:
            p["sig"] = sig(cards[cid])
    put(user, "cards", cards)
    put(user, "prices", {k: v for k, v in prices.items() if k in cards})
    put(user, "meta", meta)
    api("POST", "/rest/v1/profiles?on_conflict=user_id", {"user_id": user, "slug": slug, "public": True},
        {"Prefer": "resolution=merge-duplicates,return=minimal"})
    print(f"importadas {len(cards)} cartas, {len(prices)} precios")

if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--import":
        do_import(*a[1:4])
    elif a and a[0] == "--new":
        any_new = False
        for u in users_with_cards():
            any_new = new_only(u) or any_new
        print("nada nuevo" if not any_new else "hecho")
    else:
        for u in users_with_cards():
            full(u)
