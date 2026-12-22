#!/usr/bin/env python3
"""Genera un feed RSS (.xml) por cada lista de listas.json.

Descarga los feeds de cada podcast, se queda con los episodios más recientes
y los junta en un único feed por lista dentro de la carpeta de salida.
Solo usa la biblioteca estándar de Python (no hace falta pip install).
"""
import hashlib
import io
import json
import os
import sys
import re
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from xml.sax.saxutils import escape

# ---------- Ajustes ----------
LISTAS = os.environ.get("LISTAS", "listas.json")
SALIDA = os.environ.get("SALIDA", "public")  # carpeta que se publica
EPISODIOS_POR_PODCAST = 10        # últimos episodios que se cogen de cada podcast
MAX_EPISODIOS_POR_LISTA = 200     # tope total por lista
TIMEOUT = 30                      # segundos por feed
BASE_URL = os.environ.get("BASE_URL", "")  # p. ej. https://usuario.github.io/repo
MOSAICO = True                    # portada automática 2×2 con los 4 podcasts más recientes
MOSAICO_LADO = 1400               # px (las apps piden entre 1400 y 3000, cuadrada)
FEEDS_POR_CANAL = os.environ.get("FEEDS_POR_CANAL", "1") != "0"  # un .xml por canal de YouTube
EPISODIOS_POR_CANAL = 50          # episodios en el feed suelto de cada canal
# -----------------------------

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"
ATOM = "http://www.w3.org/2005/Atom"
CONTENT = "http://purl.org/rss/1.0/modules/content/"
UA = "Mozilla/5.0 (compatible; mis-podcasts/1.0)"


def descargar(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def texto(el, tag, ns=None):
    if el is None:
        return ""
    hijo = el.find(f"{{{ns}}}{tag}" if ns else tag)
    return (hijo.text or "").strip() if hijo is not None and hijo.text else ""


def fecha(s):
    try:
        d = parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None


def imagen(el):
    if el is None:
        return ""
    img = el.find(f"{{{ITUNES}}}image")
    if img is not None and img.get("href"):
        return img.get("href")
    img = el.find("image/url")
    return (img.text or "").strip() if img is not None and img.text else ""


# Títulos que vod2pod pone a los feeds de YouTube y que no dicen de qué canal son
TITULOS_GENERICOS = {"", "videos", "vídeos", "live streams", "directos", "shorts",
                     "uploads", "popular videos", "members-only videos"}
_nombres_youtube = {}


def es_titulo_generico(titulo):
    t = (titulo or "").strip().lower()
    return t in TITULOS_GENERICOS or t.startswith("uploads from ")


def canal_youtube(url):
    """Saca el ID del canal (UC…) de una URL de YouTube o de vod2pod, aunque
    vaya dentro del parámetro url=. Las listas de subidas (UU…, UULF…, UULV…,
    UUSH…) comparten los últimos 22 caracteres con el ID del canal."""
    texto_url = urllib.parse.unquote(url)
    m = re.search(r"(?:channel_id=|/channel/)(UC[\w-]{22})", texto_url)
    if m:
        return m.group(1)
    m = re.search(r"list=(UU[\w-]{22,24})(?![\w-])", texto_url)
    if m and len(m.group(1)) in (24, 26):
        return "UC" + m.group(1)[-22:]
    return None


def nombre_youtube(url):
    """Nombre real del canal de YouTube según su feed público (sin API key).
    Devuelve "" si la URL no es de un canal o no se puede consultar."""
    canal = canal_youtube(url)
    if not canal:
        return ""
    if canal not in _nombres_youtube:
        nombre = ""
        try:
            raiz = ET.fromstring(descargar(
                f"https://www.youtube.com/feeds/videos.xml?channel_id={canal}"))
            nombre = texto(raiz.find(f"{{{ATOM}}}author"), "name", ATOM) or texto(raiz, "title", ATOM)
        except Exception as e:
            print(f"  (no encuentro el nombre del canal {canal}: {e})", file=sys.stderr)
        _nombres_youtube[canal] = nombre
    return _nombres_youtube[canal]


def nombre_real(canal, titulo, url):
    """Nombre que se muestra delante de cada episodio. Si el feed tiene un
    título genérico (vod2pod pone «Videos»), prueba por orden: el autor de los
    episodios, el `titulo` de listas.json y el nombre del canal en YouTube."""
    propio = texto(canal, "title")
    if not es_titulo_generico(propio):
        return propio
    for item in canal.findall("item"):
        autor = texto(item, "author") or texto(item, "author", ITUNES)
        if autor and not es_titulo_generico(autor) and "@" not in autor:
            return autor
    if not es_titulo_generico(titulo):
        return titulo
    return nombre_youtube(url) or titulo or propio or url


ES_YOUTUBE = re.compile(r"https?://(www\.|m\.)?(youtube\.com|youtu\.be)/")


def episodios_de(podcast):
    """Devuelve una lista de episodios (dict) del feed de un podcast."""
    nombre, url = podcast["titulo"], podcast["feed"]
    try:
        raiz = ET.fromstring(descargar(url))
    except Exception as e:
        print(f"  ✗ {nombre}: {e}", file=sys.stderr)
        return []
    canal = raiz.find("channel")
    if canal is None:
        print(f"  ✗ {nombre}: no parece un feed RSS", file=sys.stderr)
        return []
    nombre_canal = nombre_real(canal, nombre, url)
    img_canal = imagen(canal)
    eps = []
    for item in canal.findall("item"):
        enc = item.find("enclosure")
        if enc is None or not enc.get("url"):
            continue  # sin audio/vídeo, no sirve a una app de podcasts
        d = fecha(texto(item, "pubDate"))
        if d is None:
            continue
        link = texto(item, "link")
        guid = texto(item, "guid")
        if not link and ES_YOUTUBE.match(guid):
            link = guid  # vod2pod usa la URL del vídeo como guid
        eps.append({
            "podcast": nombre_canal,
            "titulo": texto(item, "title") or "(sin título)",
            "fecha": d,
            "guid": guid or enc.get("url"),
            "link": link,
            "descripcion": texto(item, "encoded", CONTENT) or texto(item, "description"),
            "enc_url": enc.get("url"),
            "enc_tipo": enc.get("type") or "audio/mpeg",
            "enc_len": enc.get("length") or "0",
            "duracion": texto(item, "duration", ITUNES),
            "imagen": imagen(item) or img_canal,
            "imagen_canal": img_canal,
        })
    eps.sort(key=lambda e: e["fecha"], reverse=True)
    print(f"  ✓ {nombre}: {len(eps)} episodios")
    return eps  # todos; cada lista coge los EPISODIOS_POR_PODCAST más recientes


CARPETA_PORTADAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "portadas")


def portada_propia(lista):
    """Usa portadas/<nombre-de-la-lista>.jpg (o .png) del repo si existe y es una
    imagen válida. Devuelve el nombre publicado o None para usar el mosaico."""
    base = lista["archivo"].rsplit(".", 1)[0]
    for ext in ("jpg", "jpeg", "png"):
        origen = os.path.join(CARPETA_PORTADAS, f"{base}.{ext}")
        if not os.path.isfile(origen):
            continue
        try:
            datos = open(origen, "rb").read()
            try:
                from PIL import Image
                Image.open(io.BytesIO(datos)).verify()
            except ImportError:
                if not datos.startswith((b"\xff\xd8", b"\x89PNG")):
                    raise ValueError("no es JPG ni PNG")
        except Exception as e:
            print(f"  (portada {base}.{ext} no válida, uso mosaico: {e})", file=sys.stderr)
            return None
        huella = hashlib.sha1(datos).hexdigest()[:10]  # cambia si cambias la imagen
        nombre = f"portadas/{base}-p{huella}.{ext}"
        os.makedirs(os.path.join(SALIDA, "portadas"), exist_ok=True)
        with open(os.path.join(SALIDA, nombre), "wb") as f:
            f.write(datos)
        return nombre
    return None


def crear_mosaico(lista, eps):
    """Crea una portada 2×2 con las imágenes de los 4 podcasts más recientes
    de la lista. Devuelve el nombre del archivo o None si no se puede."""
    try:
        from PIL import Image, ImageOps
    except ImportError:
        print("  (sin Pillow: no se crea el mosaico; instala con: pip3 install pillow)")
        return None
    urls = []
    for ep in eps:  # ya vienen ordenados del más reciente al más antiguo
        if ep["imagen"] and ep["imagen"] not in urls:
            urls.append(ep["imagen"])
        if len(urls) == 4:
            break
    if not urls:
        return None
    # El nombre cambia cuando cambian las imágenes, para que las apps lo refresquen
    huella = hashlib.sha1("|".join(urls).encode()).hexdigest()[:10]
    nombre = f"portadas/{lista['archivo'].rsplit('.', 1)[0]}-{huella}.jpg"
    ruta = os.path.join(SALIDA, nombre)
    if os.path.exists(ruta):
        return nombre
    imagenes = []
    for u in urls:
        try:
            imagenes.append(Image.open(io.BytesIO(descargar(u))).convert("RGB"))
        except Exception as e:
            print(f"  (imagen no disponible: {u[:60]}… {e})", file=sys.stderr)
    if not imagenes:
        return None
    while len(imagenes) < 4:  # con menos de 4, se repiten
        imagenes.append(imagenes[len(imagenes) % max(1, len(imagenes))])
    mitad = MOSAICO_LADO // 2
    lienzo = Image.new("RGB", (MOSAICO_LADO, MOSAICO_LADO))
    for i, img in enumerate(imagenes[:4]):
        lienzo.paste(ImageOps.fit(img, (mitad, mitad)), ((i % 2) * mitad, (i // 2) * mitad))
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    lienzo.save(ruta, "JPEG", quality=85)
    base = lista["archivo"].rsplit(".", 1)[0] + "-"
    for viejo in os.listdir(os.path.dirname(ruta)):  # borra mosaicos anteriores de esta lista
        if viejo.startswith(base) and viejo != os.path.basename(ruta) and len(viejo) == len(base) + 14:
            os.remove(os.path.join(os.path.dirname(ruta), viejo))
    return nombre


def a_rss(lista, eps, portada=None, prefijo=True):
    """RSS de una lista. Con prefijo=False (feed de un solo canal) el título de
    cada episodio va tal cual, sin «Canal · » delante."""
    url_feed = f"{BASE_URL}/{lista['archivo']}" if BASE_URL else lista["archivo"]
    enlace = lista.get("link") or BASE_URL or url_feed
    descripcion = lista.get("descripcion") or (
        f"Lista «{lista['nombre']}»: " + ", ".join(p["titulo"] for p in lista["podcasts"]))
    ahora = format_datetime(datetime.now(timezone.utc))
    e = lambda s: escape(s or "", {'"': "&quot;"})
    partes = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<rss version="2.0" xmlns:itunes="{ITUNES}" xmlns:atom="{ATOM}">',
        "<channel>",
        f"<title>{e(lista['nombre'])}</title>",
        f"<link>{e(enlace)}</link>",
        f'<atom:link href="{e(url_feed)}" rel="self" type="application/rss+xml"/>',
        f"<description>{e(descripcion)}</description>",
        "<language>es</language>",
        f"<lastBuildDate>{ahora}</lastBuildDate>",
    ]
    imagen = lista.get("imagen") or (f"{BASE_URL}/{portada}" if portada and BASE_URL else portada)
    if imagen:
        partes += [f'<itunes:image href="{e(imagen)}"/>',
                   f"<image><url>{e(imagen)}</url><title>{e(lista['nombre'])}</title>"
                   f"<link>{e(enlace)}</link></image>"]
        if not prefijo:
            partes.append(f"<itunes:author>{e(lista['nombre'])}</itunes:author>")
    for ep in eps:
        descripcion = ep["descripcion"]
        if ES_YOUTUBE.match(ep["link"]):  # enlace tocable al vídeo, al final de las notas
            descripcion += f'<p><a href="{e(ep["link"])}">▶ Ver el vídeo en YouTube</a></p>'
        partes += [
            "<item>",
            f"<title>{e(ep['podcast'] + ' · ' + ep['titulo'] if prefijo else ep['titulo'])}</title>",
            f'<guid isPermaLink="false">{e(ep["guid"])}</guid>',
            f"<pubDate>{format_datetime(ep['fecha'])}</pubDate>",
            f'<enclosure url="{e(ep["enc_url"])}" type="{e(ep["enc_tipo"])}" length="{e(ep["enc_len"])}"/>',
            f"<description>{e(descripcion)}</description>",
            f"<itunes:author>{e(ep['podcast'])}</itunes:author>",
        ]
        if ep["link"]:
            partes.append(f"<link>{e(ep['link'])}</link>")
        if ep["duracion"]:
            partes.append(f"<itunes:duration>{e(ep['duracion'])}</itunes:duration>")
        if ep["imagen"]:
            partes.append(f'<itunes:image href="{e(ep["imagen"])}"/>')
        partes.append("</item>")
    partes += ["</channel>", "</rss>"]
    return "\n".join(partes)


# ---------- Un feed suelto por cada canal de YouTube ----------
# Para suscribirte en Overcast a cada canal por separado, con su nombre real,
# su portada y los títulos y enlaces de los vídeos (vod2pod no permite cambiarlos).
# Se guardan en <SALIDA>/canales/<nombre-del-canal>.xml; el audio sigue saliendo de vod2pod.
CARPETA_CANALES = "canales"
TIPOS_LISTA = {"UULF": "videos", "UULV": "directos", "UUSH": "shorts", "UUPS": "populares", "UU": "todo"}


def lista_youtube(url):
    """Identificador estable del feed de YouTube: la lista de subidas (UULF…,
    UULV…, UU…) aunque cambie la dirección del servidor de vod2pod."""
    texto_url = urllib.parse.unquote(url)
    m = re.search(r"list=(UU[\w-]{22,24})(?![\w-])", texto_url)
    if m and len(m.group(1)) in (24, 26):
        return m.group(1)
    canal = canal_youtube(url)
    return "UU" + canal[2:] if canal else None


def archivo_registro():
    """feeds-por-canal.json, junto a listas.json: qué .xml corresponde a cada
    feed de vod2pod. Lo lee sincronizar_overcast.py para reconocer estos feeds."""
    return os.path.join(os.path.dirname(os.path.abspath(LISTAS)), "feeds-por-canal.json")


def leer_registro():
    try:
        with open(archivo_registro(), encoding="utf-8") as f:
            return json.load(f).get("canales", {})
    except (OSError, ValueError, AttributeError):
        return {}


def portada_youtube(canal):
    """Foto del canal de YouTube (la de su página), sin API key. "" si no se puede."""
    try:
        req = urllib.request.Request(
            f"https://www.youtube.com/channel/{canal}",
            headers={"User-Agent": UA, "Cookie": "SOCS=CAI; CONSENT=YES+1",
                     "Accept-Language": "es-ES,es;q=0.9"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            html = r.read().decode("utf-8", "ignore")
    except Exception as e:
        print(f"  (no encuentro la portada del canal {canal}: {e})", file=sys.stderr)
        return ""
    m = re.search(r'<meta property="og:image" content="([^"]+)"', html)
    if not m:
        return ""
    url = m.group(1).replace("&amp;", "&")
    return re.sub(r"=s\d+(-c)?-", r"=s1400\1-", url)  # la pide grande (Overcast quiere ≥1400 px)


def nombre_archivo(nombre, lista_id, usados):
    """canales/<nombre>.xml; si dos feeds del mismo canal coinciden (vídeos y
    directos), añade el tipo: canales/<nombre>-directos.xml."""
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-") or lista_id.lower()
    tipo = TIPOS_LISTA.get(lista_id[:4], TIPOS_LISTA["UU"]) if len(lista_id) == 26 else "todo"
    for candidato in (base, f"{base}-{tipo}", f"{base}-{lista_id[-6:].lower()}"):
        archivo = f"{CARPETA_CANALES}/{candidato}.xml"
        if archivo not in usados:
            return archivo
    return f"{CARPETA_CANALES}/{lista_id}.xml"


def generar_feeds_por_canal(listas, resultados):
    """Escribe un .xml por cada canal de YouTube que tenga episodios.
    Devuelve [(nombre, archivo, n_episodios)]. Cada canal conserva su archivo
    aunque cambie de nombre, para no romper la suscripción en Overcast."""
    previo = leer_registro()
    registro, usados, hechos = {}, set(), []
    por_id = {}
    for l in listas:
        for p in l["podcasts"]:
            lid = lista_youtube(p["feed"])
            if lid and resultados.get(p["feed"]) and lid not in por_id:
                por_id[lid] = p
    for lid, p in por_id.items():  # primero los que ya tenían archivo
        if previo.get(lid, {}).get("archivo"):
            usados.add(previo[lid]["archivo"])
    for lid, p in por_id.items():
        eps = resultados[p["feed"]][:EPISODIOS_POR_CANAL]
        nombre = eps[0]["podcast"]
        if es_titulo_generico(nombre):
            nombre = p["titulo"]
        antes = previo.get(lid, {})
        archivo = antes.get("archivo") or nombre_archivo(nombre, lid, usados)
        usados.add(archivo)
        canal = canal_youtube(p["feed"])
        portada = antes.get("imagen") or portada_youtube(canal) or eps[0]["imagen_canal"]
        datos = {"nombre": nombre, "archivo": archivo, "podcasts": [], "imagen": portada,
                 "link": f"https://www.youtube.com/channel/{canal}",
                 "descripcion": f"Canal de YouTube «{nombre}», en audio con vod2pod."}
        ruta = os.path.join(SALIDA, archivo)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(a_rss(datos, eps, prefijo=False))
        registro[lid] = {"archivo": archivo, "titulo": nombre, "feed": p["feed"],
                         "imagen": portada if portada != eps[0]["imagen_canal"] else ""}
        tipo = TIPOS_LISTA.get(lid[:4]) if len(lid) == 26 else None
        etiqueta = nombre + (f" ({tipo})" if tipo in ("directos", "shorts", "populares") else "")
        hechos.append((etiqueta, archivo, len(eps)))
        print(f"→ {archivo}: {nombre}, {len(eps)} episodios")
    # Los canales que ya no están en ninguna lista se conservan en el registro
    # (y su .xml deja de actualizarse) para que Overcast no pierda la suscripción.
    for lid, datos in previo.items():
        registro.setdefault(lid, datos)
    if registro != previo:
        with open(archivo_registro(), "w", encoding="utf-8") as f:
            json.dump({"canales": registro}, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return sorted(hechos, key=lambda h: h[0].lower())


def main():
    with open(LISTAS, encoding="utf-8") as f:
        listas = json.load(f)["listas"]
    os.makedirs(SALIDA, exist_ok=True)

    # Nunca meter una lista generada aquí dentro de otra (ni de sí misma)
    if BASE_URL:
        propias = {f"{BASE_URL.rstrip('/')}/{l['archivo']}".lower() for l in listas}
        for l in listas:
            for p in [p for p in l["podcasts"] if p["feed"].rstrip("/").lower() in propias]:
                print(f"  (ignoro {p['feed']} en {l['archivo']}: es una de tus propias listas)",
                      file=sys.stderr)
                l["podcasts"].remove(p)

    # Descarga cada feed una sola vez aunque esté en varias listas
    urls = {p["feed"]: p for l in listas for p in l["podcasts"]}
    with ThreadPoolExecutor(max_workers=12) as pool:
        resultados = dict(zip(urls, pool.map(episodios_de, urls.values())))

    indice = []
    for lista in listas:
        eps, vistos = [], set()
        for p in lista["podcasts"]:
            for ep in resultados.get(p["feed"], [])[:EPISODIOS_POR_PODCAST]:
                if ep["guid"] not in vistos:  # mismo vídeo en dos feeds (p. ej. UU y UULF)
                    vistos.add(ep["guid"])
                    eps.append(ep)
        eps.sort(key=lambda e: e["fecha"], reverse=True)
        eps = eps[:MAX_EPISODIOS_POR_LISTA]
        portada = None
        if not lista.get("imagen"):  # una URL puesta en listas.json tiene prioridad
            portada = portada_propia(lista)  # 1º: portadas/<lista>.jpg del repo
            if not portada and MOSAICO:      # 2º: mosaico automático
                portada = crear_mosaico(lista, eps)
        with open(os.path.join(SALIDA, lista["archivo"]), "w", encoding="utf-8") as f:
            f.write(a_rss(lista, eps, portada))
        indice.append((lista, len(eps)))
        print(f"→ {lista['archivo']}: {len(eps)} episodios")

    canales = generar_feeds_por_canal(listas, resultados) if FEEDS_POR_CANAL else []

    # Página índice con los enlaces para suscribirse. Los enlaces son completos
    # (con BASE_URL): si la página se abre sin barra final (…/CODIGO), un enlace
    # relativo perdería /CODIGO y no llevaría a ningún sitio.
    base = BASE_URL.rstrip("/")
    enlace = lambda archivo: f"{base}/{archivo}" if base else archivo

    def fila(nombre, archivo, n):
        url = escape(enlace(archivo), {'"': "&quot;"})
        return (f'<li><a href="{url}">{escape(nombre)}</a> <small>({n} episodios)</small><br>'
                f'<code style="user-select:all;font-size:.85em">{escape(enlace(archivo))}</code></li>')

    estilo = "margin:.2em 0 1em"
    cuerpo = ("<h1>Mis listas de podcasts</h1>"
              f"<p>Copia el enlace de una lista y añádelo en AntennaPod.</p><ul>"
              + "\n".join(fila(l["nombre"], l["archivo"], n) for l, n in indice) + "</ul>")
    if canales:
        cuerpo += ("<h2>Canales de YouTube, uno a uno</h2>"
                   f"<p style=\"{estilo}\">Para Overcast: suscríbete a cada canal y mételo en tu lista «Youtube».</p><ul>"
                   + "\n".join(fila(*c) for c in canales) + "</ul>")
    with open(os.path.join(SALIDA, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mis podcasts</title><body style="font-family:sans-serif;max-width:40em;margin:2em auto;padding:0 1em;line-height:1.4">
{cuerpo}
<p><small>Actualizado: {format_datetime(datetime.now(timezone.utc))}</small></p></body></html>""")

if __name__ == "__main__":
    main()
