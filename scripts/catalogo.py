"""Keeps the page's card catalogue up to date: sets.js and cards.js (Pokémon, from TCGdex), rb.js (Riftbound, from dotgg)
and db.js (Dragon Ball Super Card Game, Masters and Fusion World, from CardTrader; needs CARDTRADER_TOKEN).

Only ADDS: new sets and new cards of existing sets. Nothing already in the files is changed or removed, so the
hand-made fixes (Spanish names, special numbering in PRINTED, Riftbound collections) are kept.
Pokémon TCG Pocket (the mobile game, series "tcgp") is left out on purpose.
A new set is only added once TCGdex lists its cards: an empty set would be useless in the page.
"rc" (Radiant Collection) is left out: its cards RC1-RC25 are already part of Legendary Treasures (bw11).

Usage: python scripts/catalogo.py     (prints what it added; writes the files only if something changed)
"""
import json, os, re, sys, time, urllib.request, urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TCGDEX = "https://api.tcgdex.net/v2/"
RB_API = "https://api.dotgg.gg/cgfw/getcards?game=riftbound&mode=indexed"
UA = {"User-Agent": "Mozilla/5.0 (catalogo de coleccion TCG)"}
J = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(2 * (i + 1))


def block(text, name, opener, closer):
    """Returns (start, end) of the JSON literal of `const NAME=...;` in text."""
    m = re.search(r"const %s=" % name, text)
    if not m:
        raise SystemExit(f"No encuentro {name}")
    start = m.end()
    assert text[start] == opener
    depth, i, instr = 0, start, False
    while i < len(text):
        ch = text[i]
        if instr:
            if ch == "\\":
                i += 1
            elif ch == '"':
                instr = False
        elif ch == '"':
            instr = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return start, i + 1
        i += 1
    raise SystemExit(f"{name} sin cerrar")


def load(text, name, opener, closer):
    a, b = block(text, name, opener, closer)
    return json.loads(text[a:b]), (a, b)


# Sets never added: their cards are already in another set.
SKIP = {"rc"}


def pokemon(added):
    sp, cp = ROOT / "sets.js", ROOT / "cards.js"
    stext, ctext = sp.read_text(encoding="utf8"), cp.read_text(encoding="utf8")
    SETS, sspan = load(stext, "SETS", "[", "]")
    CARDS, cspan = load(ctext, "CARDS", "{", "}")
    known = {s[0] for s in SETS}
    dates, new_sets = {}, []
    for meta in get(TCGDEX + "en/sets") or []:
        sid = meta["id"]
        en = get(TCGDEX + "en/sets/" + sid)
        if not en or (en.get("serie") or {}).get("id") == "tcgp" or sid in SKIP:
            continue
        es = get(TCGDEX + "es/sets/" + sid) or {}
        dates[sid] = en.get("releaseDate") or ""
        if sid not in known and not en.get("cards"):
            continue  # TCGdex knows the set but not its cards yet: try again next week
        if sid not in known:
            name_es, name_en = es.get("name") or en["name"], en["name"]
            new_sets.append([sid, name_es, name_en if name_es != name_en else "",
                             (en.get("serie") or {}).get("name") or "", (en.get("cardCount") or {}).get("official") or 0])
        es_names = {c["localId"]: c["name"] for c in es.get("cards") or []}
        have = {r[0] for r in CARDS.get(sid, [])}
        rows = []
        for c in en.get("cards") or []:
            lid = c["localId"]
            if lid in have:
                continue
            n_es, n_en = es_names.get(lid) or c["name"], c["name"]
            rows.append([lid, n_es] + ([n_en] if n_es != n_en else []))
        if rows:
            CARDS.setdefault(sid, []).extend(rows)
            added.append(f"Pokémon · {sid}: {len(rows)} carta(s) nueva(s)")
        time.sleep(0.05)
    if not new_sets and not any(a.startswith("Pokémon") for a in added):
        return False
    # New sets go in release order (newest first), before the first older set already in the list.
    for s in sorted(new_sets, key=lambda s: dates.get(s[0], "")):
        d = dates.get(s[0], "")
        pos = next((i for i, x in enumerate(SETS) if dates.get(x[0], "") and dates[x[0]] <= d), 0)
        SETS.insert(pos, s)
        added.append(f"Pokémon · set nuevo: {s[1]} ({s[0]})")
    sp.write_text(stext[:sspan[0]] + J(SETS) + stext[sspan[1]:], encoding="utf8")
    cp.write_text(ctext[:cspan[0]] + J(CARDS) + ctext[cspan[1]:], encoding="utf8")
    return True


RARITY = {"Common": "Común", "Uncommon": "Infrecuente", "Rare": "Rara", "Epic": "Épica", "Showcase": "Showcase", "Promo": "Promo"}


def riftbound(added):
    p = ROOT / "rb.js"
    text = p.read_text(encoding="utf8")
    RS, sspan = load(text, "RB_SETS", "[", "]")
    RC, cspan = load(text, "RB_CARDS", "{", "}")
    RP, pspan = load(text, "RB_PRINTED", "{", "}")
    d = get(RB_API) or {"names": [], "data": []}
    rows = [dict(zip(d["names"], r)) for r in d["data"]]
    have = {x[0] for v in RP.values() for x in v.values()}
    # Learn from the current file: printed prefix -> set, whether a set keys cards by full code, rarity in Spanish.
    pre, full_key, rar = {}, {}, {}
    for sid, v in RP.items():
        for lid, x in v.items():
            pre.setdefault(x[0].split("-")[0], sid)
            full_key[sid] = full_key.get(sid, False) or lid == x[0]
    by_code = {x[0]: (sid, lid) for sid, v in RP.items() for lid, x in v.items()}
    for r in rows:
        if r["id"] in by_code:
            sid, lid = by_code[r["id"]]
            es = next((c[2] for c in RC.get(sid, []) if c[0] == lid), None)
            if es:
                rar.setdefault((r.get("rarity"), r.get("promo")), es)
    names = {s[1].lower(): s[0] for s in RS} | {s[2].lower(): s[0] for s in RS if s[2]}
    count = 0
    for r in rows:
        code = r["id"]
        if code in have:
            continue
        prefix = code.split("-")[0]
        sid = pre.get(prefix) or names.get(str(r.get("set_name") or "").lower())
        if not sid:
            sid = "rb-" + re.sub(r"[^a-z0-9]", "", prefix.lower())
            RS.insert(0, [sid, r.get("set_name") or prefix, "", "Riftbound", 0])
            pre[prefix] = sid
            names[str(r.get("set_name") or "").lower()] = sid
            added.append(f"Riftbound · set nuevo: {r.get('set_name')} ({sid})")
        lid = code if full_key.get(sid) else code[len(prefix) + 1:]
        if any(c[0] == lid for c in RC.get(sid, [])):
            continue
        rarity = "Promo" if str(r.get("promo")) == "1" else rar.get((r.get("rarity"), r.get("promo"))) or RARITY.get(r.get("rarity"), r.get("rarity") or "")
        RC.setdefault(sid, []).append([lid, r.get("name") or code, rarity])
        cm = int(r["cmid"]) if str(r.get("cmid") or "").isdigit() else None
        RP.setdefault(sid, {})[lid] = [code, cm] if cm else [code]
        have.add(code)
        count += 1
    if not count:
        return False
    added.append(f"Riftbound: {count} carta(s) nueva(s)")
    # Replace from the end so earlier offsets stay valid.
    for (a, b), val in sorted([(sspan, RS), (cspan, RC), (pspan, RP)], key=lambda t: -t[0][0]):
        text = text[:a] + J(val) + text[b:]
    p.write_text(text, encoding="utf8")
    return True


CT = "https://api.cardtrader.com/api/v2/"
DB_HEAD = """// Dragon Ball Super Card Game catalogue (Masters and Fusion World), from CardTrader, with Cardmarket product ids.
// Generated by scripts/catalogo.py (only adds). It is big, so the page loads it only when it is needed (loadDb in index.html).
// DB_SETS: [setId, name, "", series, cards, CardTrader expansion]. DB_CARDS[setId]: [id, name, rarity (index in DB_R),
// Cardmarket product or 0, CardTrader blueprint]. The printed number is the id up to "~" (variants of one number get ~1, ~2...).
"""


def ct_get(path):
    tok = os.environ.get("CARDTRADER_TOKEN") or ""
    for i in range(3):
        try:
            req = urllib.request.Request(CT + path, headers={**UA, "Authorization": "Bearer " + tok})
            with urllib.request.urlopen(req, timeout=90) as r:
                time.sleep(0.15)  # under 10 requests/second
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise SystemExit("Falta CARDTRADER_TOKEN o no es válido")
            if i == 2:
                raise
        except Exception:
            if i == 2:
                raise
        time.sleep(2 * (i + 1))


def db_series(e):
    """Fusion World (2024-) or Masters (the original game)."""
    code, name = str(e.get("code") or "").lower(), str(e.get("name") or "")
    fw = "fusion world" in name.lower() or re.match(r"^(fb|fs|fp|sb|e\d|st0|2nd)", code)
    return "Dragon Ball · Fusion World" if fw else "Dragon Ball · Masters"


def dragonball(added):
    p = ROOT / "db.js"
    if p.exists():
        text = p.read_text(encoding="utf8")
        S, _ = load(text, "DB_SETS", "[", "]")
        C, _ = load(text, "DB_CARDS", "{", "}")
        R, _ = load(text, "DB_R", "[", "]")
    else:
        S, C, R = [], {}, []
    known = {s[0]: s for s in S}
    exps = sorted((e for e in (ct_get("expansions") or []) if e.get("game_id") == 9), key=lambda e: -e["id"])
    new_sets, count = [], 0
    for e in exps:
        sid = "db-" + re.sub(r"[^a-z0-9]", "", str(e.get("code") or e["id"]).lower())
        bps = [b for b in (ct_get("blueprints/export?expansion_id=%s" % e["id"]) or [])
               if (b.get("fixed_properties") or {}).get("collector_number")]
        if not bps:
            continue  # sealed products only
        rows = C.setdefault(sid, [])
        have_bp = {r[4] for r in rows}
        used = {r[0] for r in rows}
        for b in sorted(bps, key=lambda b: (b["fixed_properties"]["collector_number"], b["id"])):
            if b["id"] in have_bp:
                continue
            code = str(b["fixed_properties"]["collector_number"]).strip()
            lid, n = code, 0
            while lid in used:
                n += 1
                lid = "%s~%d" % (code, n)
            used.add(lid)
            rar = str(b["fixed_properties"].get("dragonball_rarity") or "")
            if rar not in R:
                R.append(rar)
            cm = (b.get("card_market_ids") or [0])[0] or 0
            rows.append([lid, b["name"], R.index(rar), cm, b["id"]])
            count += 1
        if sid not in known:
            entry = [sid, e["name"], "", db_series(e), len(rows), e["id"]]
            known[sid] = entry
            new_sets.append(entry)
        else:
            known[sid][4] = len(rows)
    if not count and not new_sets:
        return False
    S = [s for s in S] + [s for s in new_sets]
    order = {e["id"]: i for i, e in enumerate(exps)}
    S.sort(key=lambda s: order.get(s[5], 10 ** 6))  # newest CardTrader expansion first
    for s in new_sets:
        added.append(f"Dragon Ball · set nuevo: {s[1]} ({s[0]})")
    added.append(f"Dragon Ball: {count} carta(s) nueva(s)")
    p.write_text(DB_HEAD + "const DB_R=" + J(R) + ";\nconst DB_SETS=" + J(S) + ";\nconst DB_CARDS=" + J(C) + ";\n",
                 encoding="utf8")
    return True


if __name__ == "__main__":
    added = []
    changed = False
    for part in (pokemon, riftbound, dragonball):
        try:
            changed = part(added) or changed
        except Exception as e:  # one source down must not block the other
            print(f"Aviso: {part.__name__} no se pudo actualizar: {e}", file=sys.stderr)
    print("\n".join(added) if added else "El catálogo ya estaba al día.")
