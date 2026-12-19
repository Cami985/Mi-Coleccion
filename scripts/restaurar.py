"""Restore tool for the backup made by scripts/copia.py (see .github/workflows/copia.yml).

Reads the ALREADY DECRYPTED backup folder (datos.json + imagenes/) and puts profiles and docs rows (and,
optionally, the card pictures) back into Supabase. By default it only shows what it would do (dry run).
Accounts (auth) are never touched. The other site's table `games` is only touched with --incluir-games.

Env: SUPABASE_SECRET_KEY (needed only with --aplicar), SUPABASE_URL (optional).
"""
import argparse, json, os, sys, urllib.request, urllib.error, urllib.parse
from collections import Counter
from pathlib import Path

DEFAULT_URL = "https://ldjxonmaqorxgfcrdpfn.supabase.co"
BATCH = 200
CONFLICT = {"profiles": "user_id", "docs": "user_id,coll,id", "games": "id"}
KEY = ""
URL = DEFAULT_URL


def headers(extra=None):
    h = {"apikey": KEY, "Content-Type": "application/json"}
    if not KEY.startswith("sb_"):
        h["Authorization"] = "Bearer " + KEY  # legacy JWT keys
    return {**h, **(extra or {})}


def call(method, path, body=None, raw=None, extra=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(URL + path, method=method, headers=headers(extra), data=data)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path}: {e.code} {e.read()[:300]!r}")


def upsert(tabla, rows):
    for i in range(0, len(rows), BATCH):
        call("POST", f"/rest/v1/{tabla}?on_conflict={CONFLICT[tabla]}", rows[i:i + BATCH],
             extra={"Prefer": "resolution=merge-duplicates,return=minimal"})


def subir_imagen(base, ruta):
    mime = "image/jpeg" if ruta.lower().endswith((".jpg", ".jpeg")) else "image/png" if ruta.lower().endswith(".png") else "application/octet-stream"
    call("POST", f"/storage/v1/object/img/{urllib.parse.quote(ruta)}", raw=(base / ruta).read_bytes(),
         extra={"Content-Type": mime, "x-upsert": "true"})


def main(argv=None):
    global KEY, URL
    ap = argparse.ArgumentParser(
        description="Restaura una copia de seguridad (ya descifrada) en Supabase. Sin --aplicar NO cambia nada: "
                    "solo cuenta y enseña lo que haría. Las cuentas de usuario no se restauran (las gestiona Supabase Auth).",
        epilog="Pasos: 1) descifra la copia con el comando openssl que aparece al principio de copia.yml; "
               "2) ejecuta: python scripts/restaurar.py CARPETA   (prueba, no cambia nada); "
               "3) si todo cuadra, repite añadiendo --aplicar.")
    ap.add_argument("carpeta", help="carpeta de la copia ya descifrada (la que contiene datos.json)")
    ap.add_argument("--aplicar", action="store_true", help="escribe de verdad en Supabase (sin esto solo se simula)")
    ap.add_argument("--usuario", metavar="UUID", help="restaura solo a este usuario (su identificador)")
    ap.add_argument("--imagenes", action="store_true", help="vuelve a subir también las imágenes del bucket img")
    ap.add_argument("--incluir-games", action="store_true", help="restaura también «games» (es de la otra web; normalmente NO)")
    a = ap.parse_args(argv)

    base = Path(a.carpeta)
    try:
        copia = json.loads((base / "datos.json").read_text(encoding="utf8"))
    except (OSError, ValueError) as e:
        print(f"No puedo leer {base / 'datos.json'}: {e}\nLa carpeta debe ser la copia ya descifrada.")
        return 1
    tablas = copia.get("tablas", {})
    plan = {}
    for nombre in ("profiles", "docs") + (("games",) if a.incluir_games else ()):
        rows = tablas.get(nombre, [])
        if a.usuario and nombre != "games":
            rows = [r for r in rows if r.get("user_id") == a.usuario]
        plan[nombre] = rows
    imgs = []
    if a.imagenes:
        raiz = (base / "imagenes").resolve()
        for f in copia.get("imagenes", []):
            if a.usuario and not f["path"].startswith(a.usuario + "/"):
                continue
            p = (raiz / f["path"]).resolve()
            if p.is_relative_to(raiz) and p.is_file():
                imgs.append(f["path"])

    print(f"Copia del {copia.get('fecha', '?')} (proyecto {copia.get('proyecto', '?')})")
    print("MODO REAL: se va a escribir en Supabase." if a.aplicar else "PRUEBA (no se cambia nada). Añade --aplicar para restaurar de verdad.")
    for nombre, rows in plan.items():
        print(f"- {nombre}: {len(rows)} filas")
    docs = Counter((r["user_id"], r["coll"]) for r in plan["docs"])
    for u in sorted({u for u, _ in docs}):
        print(f"    usuario {u}: " + ", ".join(f"{c} {n}" for (uu, c), n in sorted(docs.items()) if uu == u))
    if a.imagenes:
        print(f"- imágenes: {len(imgs)}")
    if not a.incluir_games:
        print("(«games» es de la otra web y no se toca.)")
    print("Nota: las cuentas las gestiona Supabase Auth y esta herramienta no las restaura.")
    if not a.aplicar:
        return 0

    KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
    URL = os.environ.get("SUPABASE_URL", DEFAULT_URL).rstrip("/")
    if not KEY:
        print("Falta la variable SUPABASE_SECRET_KEY (la clave secreta de Supabase).")
        return 1
    fallos = 0
    for nombre in ("profiles", "docs", "games"):  # profiles first: docs depend on the user
        if nombre in plan and plan[nombre]:
            try:
                upsert(nombre, plan[nombre])
                print(f"Restaurado {nombre}: {len(plan[nombre])} filas")
            except RuntimeError as e:
                fallos += 1
                print(f"ERROR en {nombre}: {e}")
    for i, ruta in enumerate(imgs, 1):
        try:
            subir_imagen((base / "imagenes").resolve(), ruta)
        except RuntimeError as e:
            fallos += 1
            print(f"ERROR en imagen {ruta}: {e}")
    if a.imagenes:
        print(f"Imágenes procesadas: {len(imgs)}")
    print("Terminado" + (f" con {fallos} error(es)." if fallos else " sin errores."))
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
