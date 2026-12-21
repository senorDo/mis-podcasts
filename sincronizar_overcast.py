#!/usr/bin/env python3
"""Actualiza listas.json a partir de tus suscripciones y listas de Overcast.

Se ejecuta en tu Mac (no en GitHub):
  1. Descarga el OPML de Overcast con tu cuenta. El correo viene de la variable
     OVERCAST_EMAIL y la contraseña del Llavero de macOS: nunca están en el repo.
  2. Convierte cada lista de reproducción de Overcast en una lista de listas.json.
     Los podcasts que no estén en ninguna lista van a "Otros".
  3. Ignora tus propias listas (los .xml que genera este sistema, en GitHub o
     en tu Mac) aunque estés suscrito a ellas en Overcast, para que ninguna
     lista se meta dentro de sí misma ni de otra.
  4. Descarta los feeds privados (Tailscale, localhost, red local) para que no
     se publiquen. Las listas que tengan alguno se guardan aparte, fuera del
     repo, en ~/mis-podcasts-privado/listas.json, para servirlas desde tu Mac.
     Ahí se añaden también los canales que hayas metido sin Overcast con
     anadir_canal.py (están en ~/mis-podcasts-privado/canales.json).
  5. Pide al Mac que regenere ya la lista privada (youtube.xml), sin esperar.
  6. Si algo ha cambiado, hace commit y push; GitHub regenera los feeds.
     Si git falla (p. ej. cambios sin guardar en ~/mis-podcasts), avisa pero la
     lista privada se actualiza igualmente.

Uso:
  python3 sincronizar_overcast.py                  # descarga de Overcast y sube
  python3 sincronizar_overcast.py --opml f.opml    # usa un OPML local
  python3 sincronizar_overcast.py --sin-push       # solo actualiza listas.json
"""
import argparse
import http.cookiejar
import ipaddress
import json
import os
import plistlib
import re
import subprocess
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from generar_feeds import canal_youtube, es_titulo_generico, nombre_youtube

REPO = os.path.dirname(os.path.abspath(__file__))
LISTAS = os.path.join(REPO, "listas.json")
SERVICIO_LLAVERO = "overcast-mis-podcasts"
LISTA_SIN_CLASIFICAR = "Otros"      # pon None para descartar los que no estén en ninguna lista
IGNORAR_LISTAS = {"Most Recent", "All Episodes"}
PRIVADO = os.path.expanduser(os.environ.get("MIS_PODCASTS_PRIVADO", "~/mis-podcasts-privado"))
CANALES = os.path.join(PRIVADO, "canales.json")   # canales añadidos sin Overcast
UA = "Mozilla/5.0 (Macintosh; mis-podcasts)"
# Direcciones de tus propias listas, separadas por comas (opcional: las de
# GitHub Pages y la de tu Mac se detectan solas). Ej.: https://mac.x.ts.net/CODIGO
PROPIOS = os.environ.get("MIS_PODCASTS_PROPIOS", "")
PLIST_PRIVADO = os.path.expanduser("~/Library/LaunchAgents/com.misPodcasts.privado.plist")


def es_privada(url):
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host.endswith((".ts.net", ".local", ".lan", ".internal")) or host in ("localhost", ""):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _sin_esquema(url):
    return re.sub(r"^https?://", "", urllib.parse.unquote(url or "").strip(), flags=re.I).rstrip("/").lower()


def bases_propias():
    """Direcciones bajo las que se publican tus listas:
    - las que pongas en MIS_PODCASTS_PROPIOS,
    - la de GitHub Pages de este repo (usuario.github.io/repo),
    - la BASE_URL de la tarea del Mac que genera youtube.xml (…ts.net/CODIGO)."""
    bases = [b for b in PROPIOS.split(",") if b.strip()]
    try:
        origen = subprocess.run(["git", "-C", REPO, "remote", "get-url", "origin"],
                                capture_output=True, text=True).stdout.strip()
        m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?$", origen)
        if m:
            bases.append(f"https://{m.group(1)}.github.io/{m.group(2)}")
    except OSError:
        pass
    try:
        with open(PLIST_PRIVADO, "rb") as f:
            base = plistlib.load(f).get("EnvironmentVariables", {}).get("BASE_URL")
        if base:
            bases.append(base)
    except (OSError, plistlib.InvalidFileException, AttributeError):
        pass
    return [_sin_esquema(b) for b in bases]


def archivos_propios(anteriores=()):
    """Nombres de los .xml que genera este sistema (públicos y privados)."""
    nombres = {"youtube.xml"} | {l["archivo"] for l in anteriores if l.get("archivo")}
    try:
        with open(os.path.join(PRIVADO, "listas.json"), encoding="utf-8") as f:
            nombres |= {l["archivo"] for l in json.load(f)["listas"] if l.get("archivo")}
    except (OSError, ValueError, KeyError):
        pass
    return {n.lower() for n in nombres}


def es_feed_propio(url, bases, archivos):
    """True si la URL es una de tus propias listas: si te suscribes a ella en
    Overcast, no debe volver a entrar en ninguna lista (sería un bucle)."""
    u = _sin_esquema(url)
    if any(b and (u == b or u.startswith(b + "/")) for b in bases):
        return True
    # Sin configuración: un .xml nuestro servido desde tu Mac/red local o GitHub Pages
    partes = urllib.parse.urlparse(url)
    host = (partes.hostname or "").lower()
    nombre = partes.path.rsplit("/", 1)[-1].lower()
    return (nombre in archivos and not partes.query
            and (es_privada(url) or host.endswith(".github.io")))


def feeds_por_canal():
    """Feeds sueltos de cada canal que genera tu Mac (canales/<canal>.xml) y el
    feed de vod2pod del que sale cada uno (lo escribe generar_feeds.py)."""
    try:
        with open(os.path.join(PRIVADO, "feeds-por-canal.json"), encoding="utf-8") as f:
            return {d["archivo"].lower(): d for d in json.load(f)["canales"].values() if d.get("archivo")}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


def feed_original(url, bases, canales):
    """Si la URL es el feed suelto de un canal (…/canales/<canal>.xml), devuelve
    {titulo, feed} del feed de vod2pod que hay detrás; si no, None. Así, al meter
    esos feeds en tu lista «Youtube» de Overcast, el canal entra en youtube.xml
    como siempre (y no se ignora como si fuera una de tus listas)."""
    partes = urllib.parse.urlparse(url)
    ruta = partes.path.lower()
    for archivo, datos in canales.items():
        if not ruta.endswith("/" + archivo) or partes.query:
            continue
        u = _sin_esquema(url)
        if es_privada(url) or any(b and u.startswith(b + "/") for b in bases):
            return {"titulo": datos.get("titulo") or archivo, "feed": datos["feed"]}
    return None


def slug(texto):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "lista"


def descargar_opml():
    email = os.environ.get("OVERCAST_EMAIL")
    if not email:
        sys.exit("Falta la variable OVERCAST_EMAIL")
    try:
        clave = subprocess.run(
            ["security", "find-generic-password", "-s", SERVICIO_LLAVERO, "-a", email, "-w"],
            check=True, capture_output=True, text=True).stdout.strip()
    except subprocess.CalledProcessError:
        sys.exit(f"No encuentro la contraseña en el Llavero (servicio '{SERVICIO_LLAVERO}'). Mira el README.")
    abridor = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    abridor.addheaders = [("User-Agent", UA)]
    datos = urllib.parse.urlencode({"then": "podcasts", "email": email, "password": clave}).encode()
    abridor.open("https://overcast.fm/login", datos, timeout=30).read()
    opml = abridor.open("https://overcast.fm/account/export_opml/extended", timeout=60).read()
    if b"<opml" not in opml[:500]:
        sys.exit("Overcast no ha devuelto un OPML (¿contraseña incorrecta o demasiadas descargas seguidas?)")
    return opml


def nombres_privados_previos():
    """Nombres de los feeds privados guardados la última vez (feed → título).
    Así no se consulta YouTube en cada sincronización, y si cambias a mano un
    `titulo` en ~/mis-podcasts-privado/listas.json, se respeta."""
    try:
        with open(os.path.join(PRIVADO, "listas.json"), encoding="utf-8") as f:
            listas = json.load(f)["listas"]
    except (OSError, ValueError, KeyError):
        return {}
    return {p["feed"]: p["titulo"] for l in listas for p in l["podcasts"]
            if not es_titulo_generico(p.get("titulo"))}


def construir_listas(opml, anteriores):
    cuerpo = ET.fromstring(opml).find("body")
    feeds, privados = {}, {}
    previos = nombres_privados_previos()
    bases, archivos = bases_propias(), archivos_propios(anteriores)
    canales = feeds_por_canal()
    for f in cuerpo.iter("outline"):
        if f.get("type") == "rss" and f.get("xmlUrl"):
            original = feed_original(f.get("xmlUrl"), bases, canales)
            if original:
                print(f"[canal] {original['titulo']}: uso su feed de vod2pod")
                privados[f.get("overcastId")] = original
                continue
            if es_feed_propio(f.get("xmlUrl"), bases, archivos):
                print(f"[ignorado] {f.get('xmlUrl')} es una de tus propias listas")
                continue
            titulo = f.get("title") or f.get("text") or f.get("xmlUrl")
            destino = privados if es_privada(f.get("xmlUrl")) else feeds
            if destino is privados and es_titulo_generico(titulo):
                # vod2pod llama «Videos» a todos los canales: busca el nombre real
                titulo = previos.get(f.get("xmlUrl")) or nombre_youtube(f.get("xmlUrl")) or titulo
            destino[f.get("overcastId")] = {"titulo": titulo, "feed": f.get("xmlUrl")}

    previas = {l["nombre"]: l for l in anteriores}
    listas, listas_privadas, usados, usados_priv = [], [], set(), set()
    for p in cuerpo.iter("outline"):
        nombre = p.get("title")
        if p.get("type") != "podcast-playlist" or nombre in IGNORAR_LISTAS:
            continue
        excluir = set(filter(None, (p.get("excludePodcastIds") or "").split(",")))
        ids = [i for i in (p.get("includePodcastIds") or "").split(",") if i and i not in excluir]
        podcasts = [feeds[i] for i in ids if i in feeds]
        usados.update(i for i in ids if i in feeds)
        if podcasts:
            listas.append(lista(nombre, podcasts, previas))
        priv = [privados[i] for i in ids if i in privados]
        if priv:  # lista privada completa: sus feeds públicos + los privados
            usados_priv.update(i for i in ids if i in privados)
            listas_privadas.append(lista(nombre, podcasts + priv, {}))

    resto = [f for i, f in feeds.items() if i not in usados]
    if resto and LISTA_SIN_CLASIFICAR:
        listas.append(lista(LISTA_SIN_CLASIFICAR, resto, previas))
    resto_priv = [f for i, f in privados.items() if i not in usados_priv]
    if resto_priv:
        listas_privadas.append(lista("Otros privados", resto_priv, {}))
    return listas, listas_privadas


def lista(nombre, podcasts, previas):
    previa = previas.get(nombre, {})
    nueva = {"nombre": nombre, "archivo": previa.get("archivo") or slug(nombre) + ".xml"}
    if previa.get("imagen"):
        nueva["imagen"] = previa["imagen"]  # respeta la portada si la añadiste a mano
    nueva["podcasts"] = sorted(sin_repetidos(podcasts), key=lambda x: x["titulo"].lower())
    return nueva


def leer_canales():
    """Canales añadidos a mano con anadir_canal.py (lista → título + feed)."""
    try:
        with open(CANALES, encoding="utf-8") as f:
            return json.load(f)["canales"]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"No puedo leer {CANALES}: {e}")


def clave_feed(url):
    """Identifica un feed para no repetirlo aunque cambie la forma de la URL.
    En los de YouTube/vod2pod cuenta la lista exacta (UULF… = vídeos, UULV… =
    directos, UU… = todo), no el servidor: da igual localhost o *.ts.net.
    En el resto, la URL sin http(s):// ni barra final."""
    texto_url = urllib.parse.unquote(url or "").strip()
    m = re.search(r"list=(UU[\w-]{22,24})(?![\w-])", texto_url)
    if m and len(m.group(1)) in (24, 26):
        return "youtube:" + m.group(1)
    m = re.search(r"(?:channel_id=|/channel/)UC([\w-]{22})", texto_url)
    if m:
        return "youtube:UU" + m.group(1)   # feed del canal = lista UU… (todas las subidas)
    return re.sub(r"^https?://", "", texto_url, flags=re.I).rstrip("/").lower()


def mismo_feed(a, b):
    """True si las dos URLs son el mismo feed (para no meterlo dos veces)."""
    return clave_feed(a) == clave_feed(b)


def mismo_canal(a, b):
    """True si son del mismo canal de YouTube, aunque sean listas distintas
    (vídeos y directos). Sirve para quitar un canal entero."""
    if mismo_feed(a, b):
        return True
    ca, cb = canal_youtube(a), canal_youtube(b)
    return bool(ca) and ca == cb


def sin_repetidos(podcasts):
    """Quita feeds repetidos de una lista, conservando el primero."""
    vistos, unicos = set(), []
    for p in podcasts:
        k = clave_feed(p["feed"])
        if k not in vistos:
            vistos.add(k)
            unicos.append(p)
    return unicos


def fusionar_manuales(listas_privadas, publicas):
    """Añade a las listas privadas los canales de canales.json que no estén ya.
    Si la lista no existe (p. ej. aún no hay ningún canal suyo en Overcast), la
    crea partiendo de los podcasts públicos de la lista con el mismo nombre."""
    por_nombre = {l["nombre"].lower(): l for l in listas_privadas}
    previas = {l["nombre"].lower(): l for l in publicas}
    for c in leer_canales():
        nombre = c.get("lista") or "Youtube"
        l = por_nombre.get(nombre.lower())
        if l is None:
            base = previas.get(nombre.lower(), {})
            l = lista(base.get("nombre", nombre), list(base.get("podcasts", [])), {base.get("nombre", nombre): base})
            listas_privadas.append(l)
            por_nombre[nombre.lower()] = l
        if not any(mismo_feed(p["feed"], c["feed"]) for p in l["podcasts"]):
            l["podcasts"].append({"titulo": c["titulo"], "feed": c["feed"]})
            l["podcasts"].sort(key=lambda x: x["titulo"].lower())
    return listas_privadas


def guardar_privadas(listas_privadas):
    """Guarda las listas con feeds privados fuera del repo (nunca se suben)."""
    ruta = os.path.join(PRIVADO, "listas.json")
    if os.path.commonpath([os.path.abspath(ruta), REPO]) == REPO:
        sys.exit("La carpeta privada no puede estar dentro del repositorio")
    os.makedirs(PRIVADO, exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump({"listas": listas_privadas}, f, ensure_ascii=False, indent=2)
    for l in listas_privadas:
        n = sum(es_privada(p["feed"]) for p in l["podcasts"])
        print(f"[privada, solo en tu Mac] {l['nombre']}: {len(l['podcasts'])} podcasts ({n} privados)")


TAREA_PRIVADA = "com.misPodcasts.privado"   # la tarea de launchd que genera youtube.xml


def regenerar_privada():
    """Pide a launchd que regenere ya la lista privada (si la tarea está cargada)."""
    try:
        ok = subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{TAREA_PRIVADA}"],
                            capture_output=True).returncode == 0
    except OSError:
        ok = False
    if ok:
        print("Regenerando youtube.xml… (registro en /tmp/mis-podcasts-privado.log)")
    else:
        print("La lista privada se regenerará en su próxima pasada (cada 30 min).")


class ErrorGit(Exception):
    pass


def git(*args):
    r = subprocess.run(["git", "-C", REPO, *args], capture_output=True, text=True)
    if r.returncode:
        raise ErrorGit(f"git {args[0]} ha fallado: {(r.stderr or r.stdout).strip()}")
    return r.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--opml", help="usar este archivo OPML en vez de descargarlo")
    ap.add_argument("--sin-push", action="store_true", help="no hacer commit ni push")
    a = ap.parse_args()

    subir = not a.sin_push
    if subir:
        try:
            git("pull", "--rebase", "--quiet")
        except ErrorGit as e:
            # No se para aquí: la lista privada no depende de GitHub
            print(f"AVISO: {e}\n  Sigo con la lista privada, pero no subiré nada a GitHub.\n"
                  "  Mira qué pasa con: cd ~/mis-podcasts && git status", file=sys.stderr)
            subir = False
    anteriores = []
    if os.path.exists(LISTAS):
        with open(LISTAS, encoding="utf-8") as f:
            anteriores = json.load(f)["listas"]

    opml = open(a.opml, "rb").read() if a.opml else descargar_opml()
    listas, listas_privadas = construir_listas(opml, anteriores)
    guardar_privadas(fusionar_manuales(listas_privadas, listas))
    regenerar_privada()

    if listas == anteriores:
        print("Sin cambios en las listas públicas.")
        return
    with open(LISTAS, "w", encoding="utf-8") as f:
        json.dump({"listas": listas}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for l in listas:
        print(f"{l['nombre']}: {len(l['podcasts'])} podcasts")

    if subir:
        try:
            git("add", "listas.json")
            git("commit", "--quiet", "-m", "Sincronizar listas con Overcast")
            git("push", "--quiet")
            print("Subido a GitHub.")
        except ErrorGit as e:
            sys.exit(f"ERROR: {e}")


if __name__ == "__main__":
    main()
