#!/usr/bin/env python3
"""Añade (o quita) un canal de YouTube a tu lista privada sin pasar por Overcast.

Se ejecuta en tu Mac. A partir de la dirección del canal en YouTube:
  1. Averigua el ID del canal (UC…) y construye la URL de vod2pod, con la misma
     dirección de Tailscale que ya usan tus otros canales.
  2. Busca el nombre real del canal.
  3. Lo guarda en ~/mis-podcasts-privado/canales.json (fuera del repo), que
     sincronizar_overcast.py respeta y fusiona en cada sincronización.
  4. Lo añade ya a ~/mis-podcasts-privado/listas.json y regenera youtube.xml.

Uso:
  python3 anadir_canal.py https://www.youtube.com/@canal
  python3 anadir_canal.py https://www.youtube.com/@canal --lista "Otra lista"
  python3 anadir_canal.py https://www.youtube.com/@canal/streams   # sus directos
  python3 anadir_canal.py --quitar https://www.youtube.com/@canal
  python3 anadir_canal.py --ver                    # todo lo que hay en tus listas privadas
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime

from generar_feeds import UA, canal_youtube, nombre_youtube
from sincronizar_overcast import (CANALES, PRIVADO, REPO, es_privada, fusionar_manuales,
                                  guardar_privadas, leer_canales, mismo_canal, mismo_feed,
                                  regenerar_privada as regenerar)

LISTA_POR_DEFECTO = "Youtube"
LISTAS_PRIVADAS = os.path.join(PRIVADO, "listas.json")


def leer_json(ruta, clave):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)[clave]
    except FileNotFoundError:
        return []


def id_canal(texto):
    """ID del canal (UC…) a partir de casi cualquier dirección de YouTube:
    /@nombre, /channel/UC…, /c/…, /user/…, un vídeo o una URL de vod2pod."""
    texto = texto.strip()
    if re.fullmatch(r"UC[\w-]{22}", texto):
        return texto
    if texto.startswith("@"):
        texto = "https://www.youtube.com/" + texto
    if not texto.startswith("http"):
        texto = "https://" + texto
    directo = canal_youtube(texto)
    if directo:
        return directo
    if not re.match(r"https?://([\w-]+\.)?(youtube\.com|youtu\.be)/", texto):
        sys.exit(f"No parece una dirección de YouTube: {texto}")
    try:
        # La cookie evita la página de consentimiento de cookies de YouTube en Europa
        req = urllib.request.Request(texto, headers={"User-Agent": UA, "Cookie": "SOCS=CAI; CONSENT=YES+1",
                                                     "Accept-Language": "es-ES,es;q=0.9"})
        with urllib.request.urlopen(req, timeout=30) as r:
            html = r.read().decode("utf-8", "ignore")
    except Exception as e:
        sys.exit(f"No puedo abrir {texto}: {e}")
    for patron in (r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"',
                   r'"externalId":"(UC[\w-]{22})"',
                   r'"channelId":"(UC[\w-]{22})"'):
        m = re.search(patron, html)
        if m:
            return m.group(1)
    sys.exit("No encuentro el canal en esa página. Prueba con la dirección del canal "
             "(https://www.youtube.com/@nombre o /channel/UC…).")


def base_vod2pod(listas):
    """Dirección de vod2pod: la variable VOD2POD o la de tus canales actuales."""
    if os.environ.get("VOD2POD"):
        return os.environ["VOD2POD"].rstrip("/")
    for l in listas:
        for p in l["podcasts"]:
            if es_privada(p["feed"]) and "transcodize_rss" in p["feed"]:
                u = urllib.parse.urlparse(p["feed"])
                return f"{u.scheme}://{u.netloc}"
    sys.exit("No sé la dirección de vod2pod. Pásala una vez así:\n"
             "  VOD2POD=https://TU_MAC.TU_RED.ts.net python3 anadir_canal.py …")


def guardar_canales(canales):
    os.makedirs(PRIVADO, exist_ok=True)
    with open(CANALES, "w", encoding="utf-8") as f:
        json.dump({"canales": canales}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def publicas():
    return leer_json(os.path.join(REPO, "listas.json"), "listas")


def tipo_lista(direccion, directos=False):
    """UULV (directos) si la dirección es la pestaña de directos del canal
    (…/streams o …/live) o se pide con --directos; si no, UULF (vídeos sin Shorts)."""
    ruta = urllib.parse.urlparse(direccion if "://" in direccion else "https://" + direccion).path
    if directos or re.search(r"/(streams|live)/?$", ruta):
        return "UULV"
    return "UULF"


def anadir(direccion, nombre_lista, titulo, directos=False):
    listas = leer_json(LISTAS_PRIVADAS, "listas")
    canal = id_canal(direccion)
    tipo = tipo_lista(direccion, directos)
    # UULF = subidas del canal sin Shorts (como tus canales de Overcast); UULV = directos
    feed = f"{base_vod2pod(listas)}/transcodize_rss?url=https://youtube.com/playlist?list={tipo}{canal[2:]}"
    titulo = titulo or nombre_youtube(feed) or canal
    for l in listas:
        if l["nombre"].lower() == nombre_lista.lower() and any(mismo_feed(p["feed"], feed) for p in l["podcasts"]):
            print(f"«{titulo}» ya estaba en «{l['nombre']}»; lo guardo también como canal "
                  "añadido a mano, así se queda aunque lo quites de Overcast.")
    canales = [c for c in leer_canales() if not mismo_feed(c["feed"], feed)]
    canales.append({"lista": nombre_lista, "titulo": titulo, "feed": feed})
    guardar_canales(canales)
    guardar_privadas(fusionar_manuales(listas, publicas()))
    print(f"Añadido «{titulo}»{' (directos)' if tipo == 'UULV' else ''} a «{nombre_lista}».")
    regenerar()


def quitar(direccion):
    canal = id_canal(direccion)
    feed = f"https://youtube.com/playlist?list=UULF{canal[2:]}"
    canales = leer_canales()
    quedan = [c for c in canales if not mismo_canal(c["feed"], feed)]
    listas = leer_json(LISTAS_PRIVADAS, "listas")
    quitados = []
    for l in listas:
        antes = len(l["podcasts"])
        l["podcasts"] = [p for p in l["podcasts"] if not mismo_canal(p["feed"], feed)]
        if len(l["podcasts"]) < antes:
            quitados.append(l["nombre"])
    if len(quedan) == len(canales) and not quitados:
        sys.exit("Ese canal no está en ninguna lista privada.")
    guardar_canales(quedan)
    guardar_privadas([l for l in listas if l["podcasts"]])
    print(f"Quitado de: {', '.join(quitados) or 'canales.json'}.")
    if len(quedan) == len(canales):
        print("Ojo: ese canal viene de Overcast. Quítalo también de Overcast (o de su lista "
              "allí); si no, volverá en la próxima sincronización.")
    regenerar()


def ver():
    """Todo lo que entra en cada lista privada y de dónde viene."""
    manuales = [c["feed"] for c in leer_canales()]
    listas = leer_json(LISTAS_PRIVADAS, "listas")
    if not listas:
        print(f"Todavía no hay listas privadas en {LISTAS_PRIVADAS}. "
              "Ejecuta antes: python3 sincronizar_overcast.py")
    for l in listas:
        print(f"\n{l['nombre']} ({l.get('archivo', '')}): {len(l['podcasts'])} en total")
        for p in l["podcasts"]:
            if not es_privada(p["feed"]):
                origen = "podcast · Overcast"
            elif any(mismo_feed(p["feed"], m) for m in manuales):
                origen = "YouTube · a mano"
            else:
                origen = "YouTube · Overcast"
            print(f"  - {p['titulo']}  [{origen}]")
    if listas:
        cuando = datetime.fromtimestamp(os.path.getmtime(LISTAS_PRIVADAS)).strftime("%d/%m %H:%M")
        print(f"\nÚltima actualización de la lista privada: {cuando}. Si falta algo que "
              "añadiste en Overcast, ejecuta: python3 sincronizar_overcast.py")


def main():
    ap = argparse.ArgumentParser(description="Añade o quita canales de YouTube de tu lista privada.")
    ap.add_argument("canal", nargs="?", help="dirección del canal: https://www.youtube.com/@nombre")
    ap.add_argument("--lista", default=LISTA_POR_DEFECTO, help=f"lista de destino (por defecto «{LISTA_POR_DEFECTO}»)")
    ap.add_argument("--titulo", help="nombre que quieres que salga (por defecto, el del canal)")
    ap.add_argument("--directos", action="store_true", help="añadir los directos del canal (igual que usar su dirección …/streams)")
    ap.add_argument("--quitar", action="store_true", help="quitar el canal en vez de añadirlo")
    ap.add_argument("--ver", action="store_true", help="mostrar todo lo que hay en tus listas privadas y de dónde viene")
    a = ap.parse_args()
    if a.ver:
        return ver()
    if not a.canal:
        ap.error("falta la dirección del canal")
    quitar(a.canal) if a.quitar else anadir(a.canal, a.lista, a.titulo, a.directos)


if __name__ == "__main__":
    main()
