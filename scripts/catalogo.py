"""Keeps the page's card catalogue up to date: sets.js and cards.js (Pokémon, from TCGdex) and rb.js (Riftbound, from dotgg).

Only ADDS: new sets and new cards of existing sets. Nothing already in the files is changed or removed, so the
hand-made fixes (Spanish names, special numbering in PRINTED, Riftbound collections) are kept.
Pokémon TCG Pocket (the mobile game, series "tcgp") is left out on purpose.
A new set is only added once TCGdex lists its cards: an empty set would be useless in the page.
"rc" (Radiant Collection) is left out: its cards RC1-RC25 are already part of Legendary Treasures (bw11).

Usage: python scripts/catalogo.py     (prints what it added; writes the files only if something changed)
"""
import json, re, sys, time, urllib.request, urllib.error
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


if __name__ == "__main__":
    added = []
    changed = False
    for part in (pokemon, riftbound):
        try:
            changed = part(added) or changed
        except Exception as e:  # one source down must not block the other
            print(f"Aviso: {part.__name__} no se pudo actualizar: {e}", file=sys.stderr)
    print("\n".join(added) if added else "El catálogo ya estaba al día.")
