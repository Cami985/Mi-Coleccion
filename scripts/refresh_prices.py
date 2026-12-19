"""Price the cards of the "Mi colección Pokémon" artifact with Cardmarket's own official price guide.

Prices come only from Cardmarket's public daily files:
  https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_6.json   (6 = Pokémon)
  https://downloads.s3.cardmarket.com/productCatalog/productList/products_singles_6.json
TCGdex is used only to find each card's Cardmarket product id (idProduct) and CardTrader blueprint
from set + number, because Cardmarket's product list has no card numbers.
CardTrader (optional, needs the user's own API token) adds the cheapest offers in the card's language.
Every non-euro price (CardTrader offers, TCGplayer USD) is converted with the ECB's daily euro rates.
Runs on the user's PC and in the weekly cloud task (there: CARDTRADER_TOKEN=proxy-injected, the proxy adds the key).

Usage: python refresh_prices.py cards.json out.json [existing_prices.json imgdir]
existing_prices.json: {cardId: current prices doc} (to keep pictures already uploaded).
out.json["imgs"]: {cardId: local .webp} to upload with upload_asset; then set prices/<cardId>.img = asset url.
cards.json: JSON list of {"id","name","setId","setName","number","reverse","qty","cmId"?,"est"?: {"eur","src","d"}} (db_list of `cards`).
out.json:   {"prices": {cardId: priceDoc}, "total_trend", "ok", "fail", "qty", "guide", "at"}
"""
import json, sys, re, os, time, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, timezone

TCGDEX = "https://api.tcgdex.net/v2/en"
CM = "https://downloads.s3.cardmarket.com/productCatalog/"
UA = {"User-Agent": "pokemon-collection-refresher"}
_cache = {}
FAILED = set()  # sources that failed transiently in this run (not "not found"): their cards must keep their old price

def warn(*a):
    print(*a, file=sys.stderr)

def retry_wait(e, i):
    """Seconds to wait before retry i if error e is transient, else None (definitive failure)."""
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 429:
            try:
                return min(int(e.headers.get("Retry-After") or 0), 60) or 3 * (i + 1)
            except ValueError:
                return 3 * (i + 1)
        return 2 * (i + 1) if e.code >= 500 else None
    return 2 * (i + 1)  # timeouts, URLError, connection resets, bad JSON

# CardTrader: per-language offers. The token is the user's own, kept only on this PC
# (env CARDTRADER_TOKEN or the file ~/.cardtrader_token); without it this part is skipped.
CT = "https://api.cardtrader.com/api/v2/marketplace/products"
LANG = {"Español": "es", "Inglés": "en", "Japonés": "jp", "Francés": "fr", "Alemán": "de",
        "Italiano": "it", "Portugués": "pt", "Coreano": "kr", "Chino": "zh-CN"}  # codes checked against the API on 2026-12-10
COND = {"MT": 0, "NM": 1, "EX": 2, "GD": 3, "LP": 4, "PL": 5, "PO": 6}
CT_COND = {"Mint": 0, "Near Mint": 1, "Slightly Played": 2, "Moderately Played": 3,
           "Played": 4, "Heavily Played": 5, "Poor": 6}

def ct_token():
    t = os.environ.get("CARDTRADER_TOKEN")
    f = Path.home() / ".cardtrader_token"
    if not t and f.exists():
        t = f.read_text(encoding="utf8").strip()
    return t or None

def ct_offers(token, bp, lang):
    url = CT + "?" + urllib.parse.urlencode({"blueprint_id": bp, "language": lang})
    req = urllib.request.Request(url, headers={**UA, "Authorization": "Bearer " + token})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                time.sleep(0.15)  # stays under 10 requests/second
                return json.load(r).get(str(bp), [])
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(int(e.headers.get("Retry-After") or 3))
                continue
            if e.code == 401:
                raise SystemExit("La clave de CardTrader no es válida")
            FAILED.add("ctoffers:%s" % bp)
            return None
        except Exception:
            time.sleep(2)
    FAILED.add("ctoffers:%s" % bp)
    return None

def ct_get(token, path):
    key = "ct:" + path
    if key in _cache:
        return _cache[key]
    req = urllib.request.Request("https://api.cardtrader.com/api/v2" + path, headers={**UA, "Authorization": "Bearer " + token})
    for i in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                _cache[key] = json.load(r)
                return _cache[key]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                _cache[key] = None  # definitive: not found
                return None
            if e.code == 401:
                raise SystemExit("La clave de CardTrader no es válida")
            w = retry_wait(e, i)
            if w is None:
                warn("CardTrader %s: HTTP %s" % (path, e.code))
                break
            if i < 3:
                time.sleep(w)
        except Exception as e:
            warn("CardTrader %s: %s (intento %d)" % (path, e, i + 1))
            if i < 3:
                time.sleep(2 * (i + 1))
    warn("CardTrader %s: sin respuesta, se reintentará más tarde" % path)
    FAILED.add(key)
    return None  # transient failure: not cached

def ct_blueprint_by_cm(token, pid, set_id):
    """Fallback when TCGdex has no CardTrader id: find the CardTrader expansion with the
    same English set name and the blueprint whose card_market_ids include the Cardmarket idProduct."""
    s = fetch(TCGDEX + "/sets/" + urllib.parse.quote(set_id)) if set_id else None
    if not (token and pid and s):
        return None
    exps = [e for e in (ct_get(token, "/expansions") or []) if e.get("game_id") in (None, 5)]
    name = s["name"].strip().lower()
    cand = [e for e in exps if str(e.get("name", "")).strip().lower() == name]
    if not cand:
        # Names differ between TCGdex and CardTrader (e.g. "30th Classic Collection" is inside
        # CardTrader's "30th Celebration"): try the expansions that share the first word.
        w = name.split()[0] if name.split() else ""
        cand = [e for e in exps if w and str(e.get("name", "")).strip().lower().split()[:1] == [w]][:8]
    for e in cand:
        for b in ct_get(token, "/blueprints/export?expansion_id=%s" % e["id"]) or []:
            if pid in (b.get("card_market_ids") or []):
                return b["id"]
    return None

def median(prices):
    """Middle price of the offers (average of the two middle ones if even): an odd listing does not move it."""
    v = sorted(prices)
    if not v:
        return None
    k = len(v) // 2
    return round(v[k] if len(v) % 2 else (v[k - 1] + v[k]) / 2, 2)

def ct_price(token, bp, c):
    lang = LANG.get(c.get("lang"))
    if not (token and bp and lang):
        return None
    offers = ct_offers(token, bp, lang)
    if offers is None:
        return {"err": "CardTrader no respondió"}
    want_rev = bool(c.get("reverse"))
    mine = COND.get(c.get("cond"), 1)
    ok = []
    for o in offers:
        ph = o.get("properties_hash") or {}
        if o.get("graded") or (o.get("bundle_size") or 1) != 1 or ph.get("signed") or ph.get("altered"):
            continue
        ol = next((v for k, v in ph.items() if k.endswith("language")), None)
        if ol and str(ol).lower() != lang.lower():
            continue
        rev = any(v is True for k, v in ph.items() if "reverse" in k or k.endswith("_foil"))
        if rev != want_rev:
            continue
        cur = o["price"].get("currency") or "EUR"
        eur = to_eur(o["price"]["cents"] / 100, cur)
        if eur is None:
            continue  # unknown currency: never mix it into euro totals
        ok.append((eur, CT_COND.get(ph.get("condition"), 9), cur))
    same = sorted(p for p, cd, _ in ok if cd <= mine)
    exact = sorted(p for p, cd, _ in ok if cd == mine)  # this language and exactly this condition (for the shops menu)
    anyc = sorted(p for p, _, _ in ok)
    curs = sorted({c for _, _, c in ok})
    return {"lang": lang, "n": len(same), "nAll": len(anyc),
            "low": same[0] if same else None, "med": same[min(len(same) - 1, 2)] if same else None,
            "lowAny": anyc[0] if anyc else None, "cur": "EUR" if ok else None,
            "lowEx": exact[0] if exact else None, "medEx": median(exact), "nEx": len(exact), "cond": c.get("cond"),
            "orig": [c for c in curs if c != "EUR"] or None}

def ecb_rates():
    """Euro reference rates of the ECB: {currency: units per 1 EUR}, EUR = 1. Empty dict if unreachable."""
    if "ecb" not in _cache:
        rates = {"EUR": 1.0}
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", headers=UA), timeout=60) as r:
                xml = r.read().decode("utf8")
            for cur, rate in re.findall(r"currency=['\"](\w+)['\"]\s+rate=['\"]([\d.]+)['\"]", xml):
                rates[cur] = float(rate)
        except Exception as e:
            warn("BCE: no se pudieron leer los tipos de cambio (%s)" % e)
            FAILED.add("ecb")
        _cache["ecb"] = rates
    return _cache["ecb"]

def to_eur(amount, cur):
    """amount in cur -> EUR, or None when the currency's rate is unknown (the offer is then left out)."""
    cur = (cur or "EUR").upper()
    rate = ecb_rates().get(cur)
    if amount is None or not rate:
        return None
    return round(amount / rate, 2)

def usd_eur():
    """EUR per 1 USD from the ECB (None if unreachable)."""
    r = ecb_rates().get("USD")
    return round(1 / r, 6) if r else None

def fetch(url):
    if url in _cache:
        return _cache[url]
    for _ in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                _cache[url] = json.load(r)
                return _cache[url]
        except urllib.error.HTTPError as e:
            if e.code == 404:
                _cache[url] = None
                return None
            warn("fetch %s: HTTP %s" % (url, e.code))
            time.sleep(2)
        except Exception as e:
            warn("fetch %s: %s" % (url, e))
            time.sleep(2)
    FAILED.add(url)
    return None

def norm(n):
    n = str(n or "").strip().split("/")[0].strip().upper()
    m = re.match(r"^([A-Z]*)0*(\d+)([A-Z]*)$", n)
    return (m.group(1), int(m.group(2)), m.group(3)) if m else n

def tcgdex_id(c):
    num = norm(c.get("number"))
    if c.get("setId"):
        s = fetch(TCGDEX + "/sets/" + urllib.parse.quote(c["setId"]))
        if not s:
            return None, "set no encontrado"
        hits = [x for x in s.get("cards", []) if norm(x.get("localId")) == num]
        if len(hits) > 1:
            named = [x for x in hits if x.get("name", "").lower() == c["name"].lower()]
            if len(named) == 1:
                hits = named
        if c.get("cmId"):
            # Reprints (e.g. 30th Classic Collection) keep the original printed number, so the
            # number may not match: find the card of this set that maps to the given Cardmarket id.
            want = int(c["cmId"])
            q = c["name"].lower()
            cands = hits + [x for x in s.get("cards", []) if q in x.get("name", "").lower() and x not in hits]
            for x in cands:
                d = fetch(TCGDEX + "/cards/" + urllib.parse.quote(x["id"])) or {}
                ids = {((d.get("pricing") or {}).get("cardmarket") or {}).get("idProduct")}
                ids |= {(v.get("thirdParty") or {}).get("cardmarket") for v in d.get("variants_detailed") or []}
                if want in ids:
                    return x["id"], None
        if len(hits) > 1:
            # Several cards share this number and the name does not single one out: do not guess.
            return None, "varias cartas con el número %s en este set (%s): indica cuál con su id de Cardmarket" % (
                c.get("number"), ", ".join(x.get("name", "?") for x in hits[:4]))
        return (hits[0]["id"], None) if hits else (None, "número no encontrado en el set")
    res = fetch(TCGDEX + "/cards?name=" + urllib.parse.quote(c["name"])) or []
    if num:
        res = [x for x in res if norm(x.get("localId")) == num]
    if len(res) == 1:
        return res[0]["id"], None
    return None, "elige el set para identificarla" if res else "carta no encontrada"

IMG_LANG = {"Español": "es", "Francés": "fr", "Italiano": "it", "Portugués": "pt", "Alemán": "de"}

def card_image(tid, lang, path):
    """Download the card's picture from TCGdex (in the card's language when TCGdex has it, else English)."""
    for l in dict.fromkeys([IMG_LANG.get(lang, "en"), "en"]):
        d = fetch("https://api.tcgdex.net/v2/%s/cards/%s" % (l, urllib.parse.quote(tid))) or {}
        if not d.get("image"):
            continue
        try:
            with urllib.request.urlopen(urllib.request.Request(d["image"] + "/low.webp", headers=UA), timeout=60) as r:
                Path(path).write_bytes(r.read())
            return l
        except Exception:
            continue
    return None

def print_tid(c, tid, pid):
    """TCGdex id of this exact print: tid, or the card of c's set whose Cardmarket id is pid."""
    if tid or not c.get("setId"):
        return tid
    st = fetch(TCGDEX + "/sets/" + urllib.parse.quote(c["setId"])) or {}
    for x in st.get("cards") or []:
        d = fetch(TCGDEX + "/cards/" + urllib.parse.quote(x["id"])) or {}
        vs = d.get("variants_detailed") or []
        if pid and (((d.get("pricing") or {}).get("cardmarket") or {}).get("idProduct") == pid or
                    any((v.get("thirdParty") or {}).get("cardmarket") == pid for v in vs)):
            return x["id"]
    return None

def tcgplayer_image(tid, path):
    """Picture of this exact print from TCGplayer's public product images, for prints TCGdex has
    no picture of (e.g. the 30th Classic Collection, with its "30" stamp and gold border)."""
    d = fetch(TCGDEX + "/cards/" + urllib.parse.quote(tid)) or {}
    ids = [(v.get("thirdParty") or {}).get("tcgplayer") for v in d.get("variants_detailed") or []]
    for t in [i for i in ids if i]:
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://tcgplayer-cdn.tcgplayer.com/product/%d_in_400x400.jpg" % int(t), headers=UA), timeout=60) as r:
                data = r.read()
            if data[:3] == b"\xff\xd8\xff" and len(data) > 5000:
                Path(path).write_bytes(data)
                return "en"
        except Exception:
            continue
    return None

def same_art(c, tid, pid):
    """TCGdex id of a card with the same artwork that has a picture: for reprints such as the
    30th Classic Collection, whose own TCGdex entries have no image. Matches the original by
    name, illustrator and HP, preferring holo / ultra rare prints."""
    tid = print_tid(c, tid, pid)
    if not tid:
        return None
    me = fetch(TCGDEX + "/cards/" + urllib.parse.quote(tid)) or {}
    if not me.get("name"):
        return None
    lst = fetch(TCGDEX + "/cards?name=eq:" + urllib.parse.quote(me["name"])) or []
    best = []
    for x in lst if isinstance(lst, list) else []:
        if x.get("id") == tid or not x.get("image"):
            continue
        d = fetch(TCGDEX + "/cards/" + urllib.parse.quote(x["id"])) or {}
        if me.get("illustrator") and d.get("illustrator") != me.get("illustrator"):
            continue
        if me.get("hp") and d.get("hp") != me.get("hp"):
            continue
        r = (d.get("rarity") or "").lower()
        best.append((0 if ("holo" in r or "ultra" in r) else 1, x["id"]))
    return sorted(best)[0][1] if best else None

LAST_TID = [None]
# Official metal cards (Ultra-Premium Collections; set "metal" in cards.js): take the picture of the normal card
# with the same artwork. Keys: (setId, printed number) as in cards.js.
ART_FROM = {("metal", "4/102"): "base1-4", ("metal", "58/102"): "base1-58", ("metal", "122/172"): "swsh9-122", ("metal", "123/172"): "swsh9-123", ("metal", "205/165"): "sv03.5-205", ("metal", "106/167"): "sv06-106"}
LAST_CARD = [{}]

def finish(c):
    """Finish of the copy: "reverse" (reverse holo), "holo" or "normal" (TCGdex variant types)."""
    return "reverse" if c.get("reverse") else "holo" if c.get("holo") else "normal"

def by_finish(vs, want):
    """TCGdex variants of this finish first; for a normal copy the holo ones next (many cards only exist in holo),
    and reverse last; for a holo or reverse copy, only variants of that finish."""
    same = [v for v in vs if v.get("type") == want]
    if want != "normal":
        return same
    return same + [v for v in vs if v.get("type") not in ("normal", "reverse")] + [v for v in vs if v.get("type") == "reverse"]

def pk_tp(card, reverse, holo=False):
    """TCGplayer price (USD market price, also in EUR) from TCGdex for this print and finish, or None."""
    fx = usd_eur()
    if not (card and fx):
        return None
    want = "reverse" if reverse else "holo" if holo else "normal"
    vs = card.get("variants_detailed") or []
    # Price tables: those of the variants of this finish (per print), else the card's own one.
    tabs = [((v.get("pricing") or {}).get("tcgplayer") or {}) for v in by_finish(vs, want)] if vs else []
    tabs = [t for t in tabs if t] or [(card.get("pricing") or {}).get("tcgplayer") or {}]
    # TCGplayer keys: normal, holofoil, reverse-holofoil / reverseHolofoil, 1stEditionHolofoil...
    kind = lambda k: "reverse" if "reverse" in k.lower() else "holo" if "holo" in k.lower() else "normal"
    order = {"reverse": ["reverse"], "holo": ["holo", "normal"], "normal": ["normal", "holo"]}[want]
    for kd in order:
        for t in tabs:
            for k, q in t.items():
                if not isinstance(q, dict) or kind(k) != kd:
                    continue
                usd = next((q[n] for n in ("marketPrice", "midPrice", "lowPrice") if (q.get(n) or 0) > 0), None)
                if usd:
                    return {"usd": usd, "eur": round(usd * fx, 2), "rate": fx, "variant": k, "src": "tcgdex",
                            "pid": q.get("productId")}
    return None

def cardmarket_id(c):
    """Returns (Cardmarket idProduct, CardTrader blueprint id, reason if not found); LAST_TID[0] = TCGdex id."""
    tid, why = tcgdex_id(c) if (c.get("setId") or not c.get("cmId")) else (None, None)
    LAST_TID[0] = tid
    card = fetch(TCGDEX + "/cards/" + urllib.parse.quote(tid)) or {} if tid else {}
    LAST_CARD[0] = card
    vs = card.get("variants_detailed") or []
    pref = by_finish(vs, finish(c)) + vs
    bp = next(((v.get("thirdParty") or {}).get("cardtrader") for v in pref if (v.get("thirdParty") or {}).get("cardtrader")), None)
    if c.get("cmId"):
        return int(c["cmId"]), bp, None
    if not tid:
        return None, None, why
    # A holo print with its own Cardmarket product (some cards exist as normal and holo): use that one.
    pid = next(((v.get("thirdParty") or {}).get("cardmarket") for v in by_finish(vs, finish(c)) if c.get("holo")
                and (v.get("thirdParty") or {}).get("cardmarket")), None) or ((card.get("pricing") or {}).get("cardmarket") or {}).get("idProduct")
    if not pid:
        pid = next(((v.get("thirdParty") or {}).get("cardmarket") for v in vs if (v.get("thirdParty") or {}).get("cardmarket")), None)
    if pid and "LEGEND" in card.get("name", ""):
        # TCGdex maps both halves of a LEGEND card to Cardmarket's [Top] product. The higher
        # number is the bottom half: if the previous number is the same card, use its [Bottom] sibling.
        sid, lid = tid.rsplit("-", 1)
        prev = fetch(TCGDEX + "/cards/%s-%s" % (sid, str(int(lid) - 1).zfill(len(lid) if lid.startswith("0") else 0))) if lid.isdigit() else None
        if prev and prev.get("name") == card.get("name"):
            _bottom.append((int(pid), card["name"]))
            return None, bp, "LEGEND_BOTTOM"
    return (int(pid), bp, None) if pid else (None, bp, "sin producto en Cardmarket")

_bottom = []

def legend_bottom(P, top_pid):
    """Cardmarket lists LEGEND halves as two products, '[Top]' and '[... | Bottom]', with consecutive ids."""
    top = P.get(top_pid) or {}
    for cand in (top_pid + 1, top_pid - 1):
        b = P.get(cand) or {}
        if b.get("idExpansion") == top.get("idExpansion") and "Bottom" in b.get("name", "") \
                and b.get("name", "").split(" [")[0] == top.get("name", "").split(" [")[0]:
            return cand
    return None

# ---- Riftbound (League of Legends TCG): card docs with game "rb" or a setId starting with "rb-" ----
RB_API = "https://api.dotgg.gg/cgfw/getcards?game=riftbound&mode=indexed"

def is_rb(c):
    return c.get("game") == "rb" or str(c.get("setId") or "").startswith("rb-")

def rb_data():
    """Riftbound guide (Cardmarket game 22) and the dotgg list: printed code -> {cm, img, usd}."""
    if "rb" not in _cache:
        g = fetch(CM + "priceGuide/price_guide_22.json") or {"priceGuides": []}
        pr = fetch(CM + "productList/products_singles_22.json") or {"products": []}
        d = fetch(RB_API) or {"names": [], "data": []}
        rows = [dict(zip(d["names"], r)) for r in d["data"]]
        fx = usd_eur()
        if not g["priceGuides"]:
            FAILED.add("rb")
        _cache["rb"] = ({x["idProduct"]: x for x in g["priceGuides"]}, {x["idProduct"]: x for x in pr["products"]},
                        {r["id"].upper(): r for r in rows}, {int(r["cmid"]): r for r in rows if r.get("cmid")},
                        g.get("createdAt"), fx)
    return _cache["rb"]

# Cardmarket products that CardTrader lists without a card_market_ids link: {cm idProduct: CardTrader blueprint}.
# T1 2025 Worlds Champion Collection, alternate art (Cardmarket "V.3", printed T1A 00x/005).
RB_CT_EXTRA = {923947: 400787, 923946: 400788, 923945: 400789, 923944: 400790, 923943: 400791}

def rb_ct_map(token):
    """CardTrader blueprints for Riftbound (game 22): {cm idProduct: (blueprint id, image path)}."""
    if "rbct" not in _cache:
        m = {}
        if token:
            for e in ct_get(token, "/expansions") or []:
                if e.get("game_id") != 22:
                    continue
                for b in ct_get(token, "/blueprints/export?expansion_id=%s" % e["id"]) or []:
                    img = (b.get("image") or {}).get("url") if isinstance(b.get("image"), dict) else b.get("image_url")
                    for cm in b.get("card_market_ids") or []:
                        m[cm] = (b["id"], img)
                    for cm, bp in RB_CT_EXTRA.items():
                        if bp == b["id"]:
                            m[cm] = (b["id"], img)
        _cache["rbct"] = m
    return _cache["rbct"]

def rb_ct_price(token, bp, c):
    """Cheapest single, ungraded CardTrader offer in the card's condition or better: in its language,
    else in any language (Riftbound singles are mostly listed in Chinese)."""
    if not (token and bp):
        return None
    url = CT + "?" + urllib.parse.urlencode({"blueprint_id": bp})
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={**UA, "Authorization": "Bearer " + token}), timeout=90) as r:
            offers = json.load(r).get(str(bp), [])
    except Exception as e:
        warn("CardTrader blueprint %s: %s" % (bp, e))
        FAILED.add("ctoffers:%s" % bp)
        return {"err": "CardTrader no respondió"}
    want = (LANG.get(c.get("lang")) or "").lower()
    mine = COND.get(c.get("cond"), 1)
    rows, exact = [], []
    for o in offers:
        ph = o.get("properties_hash") or {}
        if o.get("graded") or (o.get("bundle_size") or 1) != 1 or ph.get("signed") or ph.get("altered"):
            continue
        cd = CT_COND.get(ph.get("condition"), 9)
        ol = str(ph.get("riftbound_language") or "").lower()
        if cd == mine and want and ol.startswith(want[:2]):
            ex = to_eur(o["price"]["cents"] / 100, o["price"].get("currency") or "EUR")
            if ex is not None:
                exact.append(ex)  # this language and exactly this condition (for the shops menu)
        if cd > mine:
            continue
        cur = o["price"].get("currency") or "EUR"
        eur = to_eur(o["price"]["cents"] / 100, cur)
        if eur is None:
            continue  # unknown currency: never mix it into euro totals
        rows.append((eur, str(ph.get("riftbound_language") or "").lower(), cur))
    same = sorted(x for x in rows if want and x[1].startswith(want[:2]))
    use = same or sorted(rows)
    ex = {"lowEx": min(exact) if exact else None, "medEx": median(exact), "nEx": len(exact), "cond": c.get("cond")}
    if not use:
        return {"lang": want, "n": 0, "nAll": len(offers), "low": None, "cur": None, **ex}
    return {"lang": want, "n": len(use), "nAll": len(offers), "low": use[0][0], "med": use[min(len(use) - 1, 2)][0],
            "cur": "EUR", "orig": use[0][2] if use[0][2] != "EUR" else None, "otherLang": None if same else use[0][1], **ex}

def rb_price(c, now, old, imgdir, imgs, token=None):
    """Riftbound price, most reliable source first:
    1. Cardmarket sales (trend / 30-day / overall average; the foil columns when the normal ones are empty,
       because many Riftbound cards are printed only in foil);
    2. TCGplayer market price (sales), only when dotgg links this exact Cardmarket product;
    3. CardTrader cheapest copy for sale in the card's condition or better;
    4. Cardmarket cheapest copy for sale."""
    G, P, by_code, by_cm, created, fx = rb_data()
    num = str(c.get("number") or "").strip().upper()
    pid = int(c["cmId"]) if c.get("cmId") else None
    r = (by_cm.get(pid) if pid else None) or (None if pid else by_code.get(num))
    if not r and not pid and num and c.get("setId"):
        r = by_code.get(c["setId"][3:].upper() + "-" + num.zfill(3))
    if not pid and r and r.get("cmid"):
        pid = int(r["cmid"])
    bp, ct_img = rb_ct_map(token).get(pid, (None, None)) if pid else (None, None)
    o = old.get(c["id"]) or {}
    tid = r["id"] if r else ("ct%s" % bp if bp else None)
    pic = {"tid": tid, "il": c.get("lang")}
    src_img = r.get("image") if r else ("https://www.cardtrader.com" + ct_img if ct_img else None)
    if o.get("img") and o.get("tid") == tid:
        pic["img"] = o["img"]
    elif imgdir and src_img:
        fp = str(Path(imgdir) / (c["id"] + (".webp" if src_img.endswith(".webp") else ".jpg")))
        try:
            with urllib.request.urlopen(urllib.request.Request(src_img, headers=UA), timeout=60) as resp:
                Path(fp).write_bytes(resp.read())
            imgs[c["id"]] = fp
        except Exception:
            pass
    num_ = lambda k: float(r[k]) if r and r.get(k) not in (None, "") and float(r[k]) > 0 else None
    usd, variant = (num_("price"), "normal") if num_("price") else (num_("foilPrice"), "foil")
    tp = ({"usd": usd, "eur": round(usd * fx, 2), "rate": fx, "variant": variant, "src": "dotgg",
           "pid": int(r["marketIds"]) if str(r.get("marketIds") or "").isdigit() else None} if usd and fx else None)
    ct = rb_ct_price(token, bp, c)
    base = {"game": "rb", "pid": pid, "cmName": (P.get(pid) or {}).get("name"), "rev": False, "upd": created,
            "bp": bp, "ct": ct, "tp": tp, "at": now, **pic}
    g = G.get(pid) if pid else {}
    g = g or {}
    val = lambda k: g.get(k) if (g.get(k) or 0) > 0 else None
    sfx = "" if (val("trend") or val("avg30") or val("avg")) else "-foil"
    k = lambda n: val(n + sfx)
    doc = {**base, "ok": True, "foil": bool(sfx), "trend": k("trend"), "avg": k("avg"), "low": val("low") or val("low-foil"),
           "avg1": k("avg1"), "avg7": k("avg7"), "avg30": k("avg30"), "key": "cm"}
    if doc["trend"] or doc["avg30"] or doc["avg"]:
        if not doc["trend"]:
            doc["trend"] = doc["avg30"] or doc["avg"]
        return doc
    if tp:
        return {**base, "ok": False, "key": "tp", "ct": None, "why": "sin ventas en Cardmarket: precio de ventas en TCGplayer",
                "low": doc["low"]}
    if ct and ct.get("low"):
        return {**base, "ok": False, "key": "ct", "why": "sin ventas en Cardmarket ni TCGplayer: copia más barata en CardTrader"
                + (" (en otro idioma)" if ct.get("otherLang") else ""), "low": doc["low"]}
    if doc["low"]:
        doc.update(trend=doc["low"], lowOnly=True)
        return doc
    return {**base, "ok": False, "why": "sin precio en Cardmarket, TCGplayer ni CardTrader"}

def is_db(c):
    return c.get("game") == "db" or str(c.get("setId") or "").startswith("db-")

def db_catalog():
    """db.js (Dragon Ball catalogue of the page): {setId: (CardTrader expansion, [rows])}; row = [id, name, rarity, cm, bp]."""
    if "dbcat" not in _cache:
        cat = {}
        try:
            t = (Path(__file__).resolve().parent.parent / "db.js").read_text(encoding="utf8")
            sets = json.loads(re.search(r"const DB_SETS=(\[.*?\]);\n", t, re.S).group(1))
            cards = json.loads(re.search(r"const DB_CARDS=(\{.*?\});\n", t, re.S).group(1))
            cat = {s[0]: (s[5] if len(s) > 5 else None, cards.get(s[0], [])) for s in sets}
        except Exception:
            pass
        _cache["dbcat"] = cat
    return _cache["dbcat"]

def db_data():
    """Cardmarket guide and product list of Dragon Ball Super (game 13, Masters and Fusion World together)."""
    if "db" not in _cache:
        g = fetch(CM + "priceGuide/price_guide_13.json") or {"priceGuides": []}
        pr = fetch(CM + "productList/products_singles_13.json") or {"products": []}
        if not g["priceGuides"]:
            FAILED.add("db")
        _cache["db"] = ({x["idProduct"]: x for x in g["priceGuides"]}, {x["idProduct"]: x for x in pr["products"]},
                        g.get("createdAt"))
    return _cache["db"]

def ct_image(token, exp, bp, base):
    """Download the CardTrader picture of blueprint bp (of expansion exp) to base + .jpg/.webp; returns the path or None."""
    b = next((x for x in (ct_get(token, "/blueprints/export?expansion_id=%s" % exp) or []) if x.get("id") == bp), None)
    im = (b or {}).get("image") or {}
    url = (im.get("show") or {}).get("url") or im.get("url")
    if not url:
        return None
    fp = base + (".webp" if url.endswith(".webp") else ".jpg")
    try:
        with urllib.request.urlopen(urllib.request.Request("https://cardtrader.com" + url, headers=UA), timeout=60) as resp:
            Path(fp).write_bytes(resp.read())
        return fp
    except Exception:
        return None

# Pokémon sets that TCGdex does not have: the price and the picture come from CardTrader (and Cardmarket through the
# card's cmId). "151c" (Collect 151, Simplified Chinese) is in cards.js; the Japanese and other Asian sets are in pka.js
# with setId "ct" + CardTrader expansion.
CT_PK_SETS = {"151c": 4010}

def ct_pk_exp(c):
    sid = str(c.get("setId") or "")
    return CT_PK_SETS.get(sid) or (int(sid[2:]) if re.match(r"^ct\d+$", sid) else None)

def ct_pk_blueprint(token, c, pid):
    """CardTrader blueprint of a card of a CardTrader-only set: by Cardmarket id, else by printed number and name.
    Master Ball / Poké Ball pattern prints of the same number go last (they are sold apart)."""
    bps = [b for b in ct_get(token, "/blueprints/export?expansion_id=%s" % ct_pk_exp(c)) or [] if b.get("category_id") == 73]
    hit = next((b for b in bps if pid and pid in (b.get("card_market_ids") or [])), None)
    if hit:
        return hit["id"]
    num = norm(str(c.get("number") or "").split("~")[0])
    same = [b for b in bps if norm((b.get("fixed_properties") or {}).get("collector_number")) == num]
    named = [b for b in same if b.get("name", "").lower() == str(c.get("name", "")).lower()] or same
    pattern = lambda b: "ball" in (b.get("name", "") + " " + str(b.get("version") or "")).lower()
    named.sort(key=lambda b: (pattern(b), b["id"]))
    return named[0]["id"] if named and (len(same) == 1 or named is not same) else None

def db_price(c, now, old, imgdir, imgs, token=None):
    """Dragon Ball Super price: Cardmarket sales (normal columns, or foil when a card only sells in foil), else the
    cheapest CardTrader copy in its language and condition or better, else Cardmarket's cheapest copy.
    Picture: the CardTrader one of this exact card."""
    G, P, created = db_data()
    exp, rows = db_catalog().get(c.get("setId"), (None, []))
    pid = int(c["cmId"]) if str(c.get("cmId") or "").isdigit() else None
    num = str(c.get("number") or "").strip()
    row = next((r for r in rows if pid and r[3] == pid), None) or next((r for r in rows if r[0].split("~")[0] == num), None)
    if not pid and row and row[3]:
        pid = row[3]
    aprox = False
    if not pid:
        # CardTrader does not link some cards (promos, pre-release stamps, new sets) to Cardmarket. Look for the card in
        # Cardmarket's catalogue: Fusion World names carry the code, "Goku Black (FB11-052) [Fusion World]"; Masters ones
        # are just the name. Only a single match is used (several possible products: no guess). Cardmarket often lists
        # just the normal print, so it is marked as approximate.
        code = re.sub(r"[a-z]+$", "", num.split("~")[0], flags=re.I) if re.search(r"\d", num) else ""
        name = str(c.get("name") or "").strip().lower()
        cands = [x for x in P.values() if code and "(%s)" % code.lower() in x["name"].lower()] if code else []
        if not cands and name:
            cands = [x for x in P.values() if x["name"].strip().lower() == name]
        if len(cands) == 1:
            pid, aprox = cands[0]["idProduct"], True
    bp = row[4] if row else None
    o = old.get(c["id"]) or {}
    tid = "ctdb%s" % bp if bp else None
    pic = {"tid": tid, "il": c.get("lang")}
    if o.get("img") and o.get("tid") == tid:
        pic["img"] = o["img"]
    elif imgdir and bp and exp and token:
        fp = ct_image(token, exp, bp, str(Path(imgdir) / c["id"]))
        if fp:
            imgs[c["id"]] = fp
    ct = ct_price(token, bp, c) if bp else None
    base = {"game": "db", "pid": pid, "cmName": (P.get(pid) or {}).get("name") if pid else None, "rev": False,
            **({"cmAprox": True} if aprox else {}),
            "upd": created, "bp": bp, "ct": ct, "at": now, **pic}
    g = (G.get(pid) if pid else None) or {}
    val = lambda k: g.get(k) if (g.get(k) or 0) > 0 else None
    sfx = "" if (val("trend") or val("avg30") or val("avg") or val("avg7")) else "-foil"
    k = lambda n: val(n + sfx)
    doc = {**base, "ok": True, "foil": bool(sfx), "trend": k("trend"), "avg": k("avg"), "low": val("low") or val("low-foil"),
           "avg1": k("avg1"), "avg7": k("avg7"), "avg30": k("avg30"), "key": "cm"}
    if doc["trend"] or doc["avg30"] or doc["avg"] or doc["avg7"]:
        if not doc["trend"]:
            doc["trend"] = doc["avg7"] or doc["avg30"] or doc["avg"]
        if aprox and ct and ct.get("low"):
            # Cardmarket only has the normal print: the card's value is this exact version on CardTrader; the
            # Cardmarket figures stay in the document for the shops menu ("normal print").
            return {**doc, "ok": False, "key": "ct",
                    "why": "Cardmarket solo tiene la versión normal: copia más barata de esta versión en CardTrader"}
        return doc
    if ct and ct.get("low"):
        return {**base, "ok": False, "key": "ct", "low": doc["low"],
                "why": ("sin ventas en Cardmarket" if pid else "no está en Cardmarket") + ": copia más barata en CardTrader"}
    if doc["low"]:
        doc.update(trend=doc["low"], lowOnly=True)
        return doc
    return {**base, "ok": False, "why": "sin precio en Cardmarket ni en CardTrader"}

def ref_value(doc):
    """(EUR value, source) the page shows: Cardmarket (or the manual estimate) when ok; else the source in
    doc["key"] (TCGplayer / CardTrader); else CardTrader, then TCGplayer."""
    if doc.get("ok"):
        v = doc.get("trend") or doc.get("avg30") or doc.get("avg")
        return (v, "est" if doc.get("est") else "cm") if v else (None, None)
    ct = (doc.get("ct") or {}).get("low") if (doc.get("ct") or {}).get("cur") in (None, "EUR") else None
    tp = (doc.get("tp") or {}).get("eur")
    if doc.get("key") == "tp" and tp:
        return tp, "tp"
    if ct:
        return ct, "ct"
    if tp:
        return tp, "tp"
    return None, None

def main(src, dst, existing=None, imgdir=None):
    cards = json.load(open(src, encoding="utf8"))
    old = json.load(open(existing, encoding="utf8")) if existing else {}
    imgs = {}
    guide = fetch(CM + "priceGuide/price_guide_6.json")
    prods = fetch(CM + "productList/products_singles_6.json")
    if not guide:
        sys.exit("No se pudo descargar el índice de precios de Cardmarket")
    G = {p["idProduct"]: p for p in guide["priceGuides"]}
    P = {p["idProduct"]: p for p in (prods or {}).get("products", [])}
    token = ct_token()
    out, total, ok, fail = {}, 0.0, 0, 0
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for c in cards:
        if is_rb(c) or is_db(c):
            doc = (db_price if is_db(c) else rb_price)(c, now, old, imgdir, imgs, token)
            out[c["id"]] = doc
            v, _ = ref_value(doc)
            if v:
                ok += 1
                total += v * (c.get("qty") or 1)
            else:
                fail += 1
            continue
        pid, bp, why = cardmarket_id(c)
        if not pid and c.get("lang") == "Chino":
            why = "Cardmarket no vende cartas en chino"
        ctset = bool(ct_pk_exp(c))
        if ctset:
            why = None if pid else "sin producto en Cardmarket"
            bp = bp or (ct_pk_blueprint(token, c, pid) if token else None)
        if why == "LEGEND_BOTTOM":
            pid = legend_bottom(P, _bottom[-1][0])
            why = None if pid else "no se encontró la mitad inferior en Cardmarket"
        if token and pid and not bp and not ctset:
            bp = ct_blueprint_by_cm(token, pid, c.get("setId"))
        ct = ct_price(token, bp, c)
        tid = LAST_TID[0] or ART_FROM.get((c.get("setId"), c.get("number")))
        tp = pk_tp(LAST_CARD[0] if tid else None, c.get("reverse"), c.get("holo"))
        # Picture: keep the one already uploaded for this same card and language, else download it
        # to imgdir/<cardId>.webp; Claude uploads it as an artifact asset and writes its url as `img`.
        o = old.get(c["id"]) or {}
        pic = {"tid": "ct%s" % bp if ctset and bp else tid, "il": c.get("lang")}
        if o.get("img") and o.get("tid") == pic["tid"] and o.get("il") == c.get("lang"):
            pic["img"] = o["img"]
        elif imgdir and ctset:
            fp = bp and token and ct_image(token, ct_pk_exp(c), bp, str(Path(imgdir) / c["id"]))
            if fp:
                imgs[c["id"]] = fp
        elif imgdir and (tid or pid):
            fp = str(Path(imgdir) / (c["id"] + ".webp"))
            ok_img = tid and card_image(tid, c.get("lang"), fp)
            if not ok_img:
                # This exact print from TCGplayer (a JPEG: saved as <cardId>.jpg).
                pt = print_tid(c, tid, pid)
                jp = fp[:-5] + ".jpg"
                ok_img = pt and tcgplayer_image(pt, jp)
                if ok_img:
                    fp = jp
            if not ok_img:
                # No picture for this print (e.g. a new reprint): use the original card with the
                # same name and printed number, which has the same artwork.
                alt, _ = tcgdex_id({**c, "setId": "", "cmId": None})
                ok_img = alt and card_image(alt, c.get("lang"), fp)
            if not ok_img:
                # Else the original found by name, illustrator and HP.
                alt = same_art(c, tid, pid)
                ok_img = alt and card_image(alt, c.get("lang"), fp)
            if ok_img:
                imgs[c["id"]] = fp
        g = G.get(pid) if pid else None
        if pid and not g:
            why = "sin precio en el índice de Cardmarket"
        est = c.get("est") or {}
        if not g and est.get("eur"):
            # No Cardmarket price: use the manual estimate stored on the card (e.g. eBay sold listings).
            v = float(est["eur"])
            out[c["id"]] = {"ok": True, "est": True, "pid": pid, "cmName": est.get("src") or "Estimación manual",
                            "rev": False, "trend": v, "avg": None, "low": None, "avg1": None, "avg7": None,
                            "avg30": None, "upd": est.get("d"), "bp": bp, "ct": ct, "tp": tp, "at": now, **pic}
            ok += 1
            total += v * (c.get("qty") or 1)
            continue
        if not g:
            doc = {"ok": False, "why": why, "pid": pid, "cmName": (P.get(pid) or {}).get("name") if pid else None,
                   "bp": bp, "ct": ct, "tp": tp, "at": now, **pic}
            v, k = ref_value(doc)
            if v:
                doc["key"] = k
                doc["why"] = (why or "sin precio en Cardmarket") + ": copia más barata en CardTrader"
                ok += 1
                total += v * (c.get("qty") or 1)
            else:
                fail += 1
            out[c["id"]] = doc
            continue
        sfx = "-holo" if c.get("reverse") else ""
        pick = lambda k: g.get(k + sfx) if (g.get(k + sfx) or 0) > 0 else None
        doc = {"ok": True, "pid": pid, "cmName": (P.get(pid) or {}).get("name"), "rev": bool(sfx),
               "trend": pick("trend"), "avg": pick("avg"), "low": pick("low"),
               "avg1": pick("avg1"), "avg7": pick("avg7"), "avg30": pick("avg30"),
               "upd": guide.get("createdAt"), "bp": bp, "ct": ct, "tp": tp, "at": now, **pic}
        if not (doc["trend"] or doc["avg30"] or doc["avg"]) and doc["low"] and not sfx:
            # No sales yet on Cardmarket (no trend/averages): use the cheapest copy for sale there.
            doc.update(trend=doc["low"], lowOnly=True)
        if not (doc["trend"] or doc["avg30"] or doc["avg"]):
            doc.update(ok=False, why="sin precio reverse en Cardmarket" if sfx else "sin precio en Cardmarket")
            fail += 1
        else:
            ok += 1
            total += (doc["trend"] or doc["avg30"] or doc["avg"]) * (c.get("qty") or 1)
        out[c["id"]] = doc
    # Per-card price history (one point per local day, last 120 days) for the daily change view:
    # t trend, a30 avg30, a7 avg7, lo low, l CardTrader low in the card's language.
    # A point is the reference value (t) and its source (k): Cardmarket when it has a price, else the
    # fallback the page uses, so cards priced from TCGplayer or CardTrader also get their history.
    # g = date of Cardmarket's price file. If nothing changed since the last point (same file, same
    # values), no new point is added: a stale Cardmarket file is not a new market observation.
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo("Europe/Madrid")).date().isoformat()
    except Exception:
        today = datetime.now().date().isoformat()
    SAME = ("t", "a30", "a7", "lo", "l", "tp", "k", "g")
    for cid, doc in out.items():
        h = [x for x in ((old.get(cid) or {}).get("hist") or []) if isinstance(x, dict) and x.get("d") != today]
        if doc.get("pid") and (old.get(cid) or {}).get("pid") not in (None, doc.get("pid")):
            h = []  # the card now maps to another product: old prices are not comparable
        v, k = ref_value(doc)
        if v:
            pt = {"d": today, "t": v, "k": k, "a30": doc.get("avg30"), "a7": doc.get("avg7"),
                  "lo": doc.get("low"), "l": ((doc.get("ct") or {}).get("low")),
                  "tp": ((doc.get("tp") or {}).get("eur")), "g": doc.get("upd")}
            last = sorted(h, key=lambda x: x["d"])[-1] if h else None
            if not (last and all(last.get(f) == pt.get(f) for f in SAME)):
                h.append(pt)
        doc["hist"] = sorted(h, key=lambda x: x["d"])[-120:]
    json.dump({"prices": out, "total_trend": round(total, 2), "ok": ok, "fail": fail, "fx": usd_eur(),
               "qty": sum(c.get("qty") or 1 for c in cards), "guide": guide.get("createdAt"), "at": now,
               "cardtrader": bool(token), "imgs": imgs},
              open(dst, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    print(f"guide={guide.get('createdAt')} ok={ok} fail={fail} total_trend={total:.2f} cardtrader={'sí' if token else 'sin clave'} imagenes_nuevas={len(imgs)}")

if __name__ == "__main__":
    main(*sys.argv[1:5])
