#!/usr/bin/env python3
"""Genera un feed RSS (.xml) por cada lista de listas.json.

Descarga los feeds de cada podcast, se queda con los episodios más recientes
y los junta en un único feed por lista dentro de la carpeta de salida.
Solo usa la biblioteca estándar de Python (no hace falta pip install).
"""
import json
import os
import sys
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
    nombre_canal = texto(canal, "title") or nombre
    img_canal = imagen(canal)
    eps = []
    for item in canal.findall("item"):
        enc = item.find("enclosure")
        if enc is None or not enc.get("url"):
            continue  # sin audio/vídeo, no sirve a una app de podcasts
        d = fecha(texto(item, "pubDate"))
        if d is None:
            continue
        eps.append({
            "podcast": nombre_canal,
            "titulo": texto(item, "title") or "(sin título)",
            "fecha": d,
            "guid": texto(item, "guid") or enc.get("url"),
            "link": texto(item, "link"),
            "descripcion": texto(item, "encoded", CONTENT) or texto(item, "description"),
            "enc_url": enc.get("url"),
            "enc_tipo": enc.get("type") or "audio/mpeg",
            "enc_len": enc.get("length") or "0",
            "duracion": texto(item, "duration", ITUNES),
            "imagen": imagen(item) or img_canal,
        })
    eps.sort(key=lambda e: e["fecha"], reverse=True)
    print(f"  ✓ {nombre}: {len(eps)} episodios")
    return eps[:EPISODIOS_POR_PODCAST]


def a_rss(lista, eps):
    url_feed = f"{BASE_URL}/{lista['archivo']}" if BASE_URL else lista["archivo"]
    ahora = format_datetime(datetime.now(timezone.utc))
    e = lambda s: escape(s or "", {'"': "&quot;"})
    partes = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<rss version="2.0" xmlns:itunes="{ITUNES}" xmlns:atom="{ATOM}">',
        "<channel>",
        f"<title>{e(lista['nombre'])}</title>",
        f"<link>{e(BASE_URL or url_feed)}</link>",
        f'<atom:link href="{e(url_feed)}" rel="self" type="application/rss+xml"/>',
        f"<description>Lista «{e(lista['nombre'])}»: "
        f"{e(', '.join(p['titulo'] for p in lista['podcasts']))}</description>",
        "<language>es</language>",
        f"<lastBuildDate>{ahora}</lastBuildDate>",
    ]
    if lista.get("imagen"):
        partes.append(f'<itunes:image href="{e(lista["imagen"])}"/>')
    for ep in eps:
        partes += [
            "<item>",
            f"<title>{e(ep['podcast'] + ' · ' + ep['titulo'])}</title>",
            f'<guid isPermaLink="false">{e(ep["guid"])}</guid>',
            f"<pubDate>{format_datetime(ep['fecha'])}</pubDate>",
            f'<enclosure url="{e(ep["enc_url"])}" type="{e(ep["enc_tipo"])}" length="{e(ep["enc_len"])}"/>',
            f"<description>{e(ep['descripcion'])}</description>",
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


def main():
    with open(LISTAS, encoding="utf-8") as f:
        listas = json.load(f)["listas"]
    os.makedirs(SALIDA, exist_ok=True)

    # Descarga cada feed una sola vez aunque esté en varias listas
    urls = {p["feed"]: p for l in listas for p in l["podcasts"]}
    with ThreadPoolExecutor(max_workers=12) as pool:
        resultados = dict(zip(urls, pool.map(episodios_de, urls.values())))

    indice = []
    for lista in listas:
        eps = [ep for p in lista["podcasts"] for ep in resultados.get(p["feed"], [])]
        eps.sort(key=lambda e: e["fecha"], reverse=True)
        eps = eps[:MAX_EPISODIOS_POR_LISTA]
        with open(os.path.join(SALIDA, lista["archivo"]), "w", encoding="utf-8") as f:
            f.write(a_rss(lista, eps))
        indice.append((lista, len(eps)))
        print(f"→ {lista['archivo']}: {len(eps)} episodios")

    # Página índice sencilla con los enlaces para suscribirse
    filas = "\n".join(
        f'<li><a href="{escape(l["archivo"])}">{escape(l["nombre"])}</a> ({n} episodios)</li>'
        for l, n in indice
    )
    with open(os.path.join(SALIDA, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!DOCTYPE html><html lang="es"><meta charset="utf-8">
<title>Mis podcasts</title><body style="font-family:sans-serif;max-width:40em;margin:2em auto">
<h1>Mis listas de podcasts</h1><p>Copia el enlace de una lista y añádelo en Overcast o AntennaPod.</p>
<ul>{filas}</ul><p><small>Actualizado: {format_datetime(datetime.now(timezone.utc))}</small></p></body></html>""")


if __name__ == "__main__":
    main()
