# Mis podcasts

Feeds RSS propios, uno por lista temática, que se regeneran cada 30 minutos con GitHub Actions y se publican en GitHub Pages. Puedes suscribirte a las mismas URL desde Overcast y AntennaPod.

## Archivos

| Archivo | Para qué sirve |
|---|---|
| `listas.json` | Las listas y los podcasts de cada una (título + URL del feed). **Es el único archivo que tendrás que tocar.** |
| `generar_feeds.py` | Descarga los feeds y crea un `.xml` por lista en la carpeta `public/`. Solo usa Python estándar. |
| `.github/workflows/actualizar-feeds.yml` | Ejecuta el script cada 30 min y publica `public/` en GitHub Pages. |
| `sincronizar_overcast.py` | (Opcional, se ejecuta en tu Mac) Rehace `listas.json` a partir de tus listas de Overcast y lo sube. |
| `anadir_canal.py` | (Opcional, se ejecuta en tu Mac) Añade o quita un canal de YouTube de tu lista privada **sin pasar por Overcast**. |
| `mac/com.misPodcasts.sincronizar.plist` | Plantilla para que el Mac ejecute la sincronización cada 6 horas. |
| `mac/com.misPodcasts.privado.plist` y `mac/com.misPodcasts.servidor.plist` | (Opcional) Plantillas para generar y servir desde tu Mac las listas con feeds privados (YouTube vía vod2pod). |

Todos los archivos (`listas.json`, `generar_feeds.py`, `README.md`…) van en la **raíz** del repositorio, no dentro de otra carpeta. Si no, el workflow falla.

## Puesta en marcha (una sola vez)

1. Sube todos los archivos a la rama `main` del repositorio, **incluida la carpeta oculta `.github`**.
   Si los subes desde la web de GitHub (“Add file → Upload files”), arrastra la carpeta completa para que se mantenga la ruta `.github/workflows/`.
2. En el repositorio ve a **Settings → Pages** y en **Source** elige **GitHub Actions**.
3. Ve a la pestaña **Actions**. Si te pide habilitar los workflows, acéptalo.
   Abre **Actualizar feeds** y pulsa **Run workflow** para lanzarlo la primera vez.
4. Cuando termine (1–3 min) tendrás tus feeds en:

   - https://senordo.github.io/mis-podcasts/ (página con todos los enlaces)
   - https://senordo.github.io/mis-podcasts/noticias.xml
   - https://senordo.github.io/mis-podcasts/cultura.xml
   - https://senordo.github.io/mis-podcasts/musica.xml
   - https://senordo.github.io/mis-podcasts/this-is-the-end.xml
   - https://senordo.github.io/mis-podcasts/entretenimiento.xml
   - https://senordo.github.io/mis-podcasts/youtube.xml

> GitHub Pages gratis requiere que el repositorio sea **público**.

## Suscribirse

- **Overcast (Mac/iPhone):** botón **+** → **Add URL** → pega la URL del `.xml`.
- **AntennaPod (Android):** **Añadir podcast** → **Añadir podcast por dirección RSS** → pega la URL.

## Sincronizar automáticamente con Overcast (opcional)

Así no tienes que editar `listas.json`: tus **listas de reproducción de Overcast** pasan a ser tus feeds.
Si añades un podcast en Overcast y lo metes en una lista (p. ej. "Música"), aparecerá en `musica.xml`.
Los podcasts que no estén en ninguna lista van a `otros.xml`.

Se ejecuta en tu Mac porque Overcast pide iniciar sesión para exportar. Tu correo y tu contraseña **nunca se suben a GitHub**: el correo va en un archivo que solo está en tu Mac y la contraseña en el Llavero de macOS.

1. **Clona el repo en tu Mac** (en Terminal), en tu carpeta de usuario:
   ```bash
   cd ~ && git clone https://github.com/senorDo/mis-podcasts.git
   ```
   Comprueba que puedes hacer `git push` desde ahí sin que te pida nada (si no, instala [GitHub Desktop](https://desktop.github.com) o ejecuta `gh auth login`).
2. **Guarda tu contraseña de Overcast en el Llavero**. Cambia el correo; el Terminal te pedirá la contraseña:
   ```bash
   security add-generic-password -s overcast-mis-podcasts -a "tu@correo.com" -w
   ```
3. **Pruébalo una vez a mano**:
   ```bash
   cd ~/mis-podcasts && OVERCAST_EMAIL="tu@correo.com" python3 sincronizar_overcast.py
   ```
   La primera vez macOS puede preguntar si `security` puede usar el Llavero: pulsa **Permitir siempre**.
4. **Prográmalo cada 6 horas**: copia la plantilla, cambia `TU_USUARIO` y `TU_CORREO_DE_OVERCAST`, y actívala:
   ```bash
   cp ~/mis-podcasts/mac/com.misPodcasts.sincronizar.plist ~/Library/LaunchAgents/
   open -e ~/Library/LaunchAgents/com.misPodcasts.sincronizar.plist   # edita y guarda
   launchctl load ~/Library/LaunchAgents/com.misPodcasts.sincronizar.plist
   ```
   El registro queda en `/tmp/mis-podcasts-sync.log`. Para pararlo: `launchctl unload` con la misma ruta.

Con la sincronización activada, no edites `listas.json` a mano: se sobrescribe con lo que haya en Overcast. Lo único que conserva es la `imagen` de cada lista. Tampoco edites `~/mis-podcasts-privado/listas.json` para añadir canales (también se rehace): usa `anadir_canal.py` (ver *Añadir y quitar canales sin Overcast*).

## Lista de YouTube privada, servida desde tu Mac (opcional)

Tus feeds de vod2pod (`*.ts.net`) no se publican en GitHub. En su lugar, `sincronizar_overcast.py` guarda las listas de Overcast que los contienen en `~/mis-podcasts-privado/listas.json` (**fuera del repo**). Tu Mac genera con ellas `youtube.xml` cada 30 min y lo sirve por Tailscale bajo una ruta secreta. Así la lista sigue a Overcast sin aparecer en ningún sitio público.

Necesitas tener hecha antes la sincronización con Overcast (apartado anterior). Cambia `TU_USUARIO` en los comandos y las plantillas.

1. **Inventa tu código secreto** (es la "contraseña" de la URL; no lo compartas):
   ```bash
   openssl rand -hex 16
   ```
2. **Prepara la carpeta y genera la lista una vez**:
   ```bash
   mkdir -p ~/mis-podcasts-privado/web
   ln -s . ~/mis-podcasts-privado/web/TU_CODIGO
   cd ~/mis-podcasts && LISTAS=~/mis-podcasts-privado/listas.json SALIDA=~/mis-podcasts-privado/web python3 generar_feeds.py
   ```
3. **Activa las dos tareas** (servidor local y regeneración cada 30 min). Copia las plantillas, cambia `TU_USUARIO`, `TU_CODIGO` y `TU_MAC.TU_RED.ts.net` (tu dirección de Tailscale) en ellas, y cárgalas:
   ```bash
   cp ~/mis-podcasts/mac/com.misPodcasts.{privado,servidor}.plist ~/Library/LaunchAgents/
   open -e ~/Library/LaunchAgents/com.misPodcasts.privado.plist ~/Library/LaunchAgents/com.misPodcasts.servidor.plist
   launchctl load ~/Library/LaunchAgents/com.misPodcasts.servidor.plist
   launchctl load ~/Library/LaunchAgents/com.misPodcasts.privado.plist
   ```
4. **Publica solo esa ruta con Tailscale**, junto a vod2pod (que sigue en la raíz):
   ```bash
   tailscale funnel --bg --set-path=/TU_CODIGO http://127.0.0.1:8090
   tailscale funnel status
   ```
   (Si `tailscale` no se encuentra en Terminal, en la app de Tailscale: *Settings → Install CLI*.)
   Para que la lista privada también tenga portada en mosaico, instala Pillow una vez: `/usr/bin/python3 -m pip install --user pillow`.
5. **Suscríbete** (usa tu dirección de Tailscale, la misma que ya usas con vod2pod) en Overcast/AntennaPod/Pocket Casts a:
   `https://TU_MAC.TU_RED.ts.net/TU_CODIGO/youtube.xml`

Cuando añadas un canal de YouTube en Overcast (con su URL de vod2pod) y lo metas en tu lista "Youtube", aparecerá en este feed tras la siguiente sincronización. Igual que los vídeos, solo funciona con el Mac mini encendido.

### Qué entra en `youtube.xml` (privado)

Se juntan tres fuentes, sin repetir ningún feed:

| Fuente | Cómo llega | Al borrarlo |
| --- | --- | --- |
| Podcasts normales que tengas en la lista «Youtube» de Overcast | Sincronización con Overcast | Quítalo de la lista en Overcast → desaparece en la siguiente sincronización |
| Canales de vod2pod que tengas en esa lista de Overcast | Sincronización con Overcast | Igual: quítalo en Overcast |
| Canales añadidos con `anadir_canal.py` | Al momento | `python3 anadir_canal.py --quitar …` |

- Un feed cuenta como repetido si es la misma URL, o si es la misma lista de YouTube (`UULF…`) aunque el servidor de vod2pod sea otro (`localhost` o `*.ts.net`). Los vídeos (`UULF…`) y los directos (`UULV…`) del mismo canal son feeds distintos y entran los dos; si un mismo vídeo aparece en ambos, sale una sola vez.
- Si un canal está a la vez en Overcast y añadido a mano, se queda aunque lo borres de Overcast.
- El `youtube.xml` público (GitHub) solo tiene los podcasts normales; el privado tiene todo.
- **Puedes suscribirte en Overcast a tu propio `youtube.xml`** (o a cualquier otra de tus listas) sin miedo a un bucle: la sincronización reconoce tus propias listas y las ignora en todas partes (no entran en ninguna lista, ni en «Otros»). Las detecta sola por la dirección de GitHub Pages del repo, por la `BASE_URL` de `~/Library/LaunchAgents/com.misPodcasts.privado.plist` (tu `…ts.net/TU_CODIGO`) y por el nombre de los `.xml` que genera. Si sirves tus listas desde otra dirección, añádela en la variable `MIS_PODCASTS_PROPIOS` (varias separadas por comas). En el registro verás `[ignorado] … es una de tus propias listas`.

**Si falta algo que añadiste en Overcast,** la sincronización no ha llegado a ejecutarse (va cada 6 horas) o ha fallado. Compruébalo así:

```bash
cd ~/mis-podcasts
python3 anadir_canal.py --ver          # todo lo que hay en cada lista privada y de dónde viene
python3 sincronizar_overcast.py        # sincroniza ya y regenera youtube.xml
tail -n 30 /tmp/mis-podcasts-sync.log  # errores de la sincronización automática
```

Si sale `AVISO: git pull ha fallado … unstaged changes`, tienes cambios sin guardar en `~/mis-podcasts`. La lista privada se actualiza igual, pero no se sube nada a GitHub hasta que lo resuelvas (`git status`; si no quieres esos cambios, `git stash`).

### Añadir y quitar canales sin Overcast

Además de añadirlos en Overcast, puedes meter un canal de YouTube directamente desde Terminal en tu Mac. Solo necesitas la dirección del canal (la que ves en YouTube al entrar en él, p. ej. `https://www.youtube.com/@nombre`):

```bash
cd ~/mis-podcasts
python3 anadir_canal.py https://www.youtube.com/@nombre
```

El script averigua el canal, construye su URL de vod2pod (con la misma dirección de Tailscale que ya usan tus otros canales), busca su nombre real, lo añade a la lista «Youtube» y regenera `youtube.xml` en ese momento. No hace falta tocar Overcast ni GitHub.

Otros usos:

```bash
python3 anadir_canal.py --ver                                         # todo lo que hay en cada lista y de dónde viene
python3 anadir_canal.py --quitar https://www.youtube.com/@nombre      # quitar un canal
python3 anadir_canal.py https://www.youtube.com/@nombre --lista "Música"   # meterlo en otra lista privada
python3 anadir_canal.py https://www.youtube.com/@nombre --titulo "Otro nombre"
python3 anadir_canal.py https://www.youtube.com/@nombre/streams        # sus directos (o añade --directos)
```

- Los canales añadidos así se guardan en `~/mis-podcasts-privado/canales.json` (**fuera del repo**, nunca se suben). La sincronización con Overcast los respeta: los vuelve a añadir cada vez, así que no se pierden.
- Si la lista indicada no existe aún, se crea un `.xml` nuevo con su nombre (p. ej. `--lista "Música"` → `musica.xml`), con los podcasts públicos de la lista de Overcast del mismo nombre más tus canales.
- **Quitar:** si el canal lo añadiste con el script, `--quitar` lo elimina del todo. Si viene de Overcast, `--quitar` lo saca del feed ahora, pero volverá en la siguiente sincronización: quítalo también en Overcast (o sácalo de su lista allí).
- **Directos:** si la dirección acaba en `/streams` (la pestaña «En directo» del canal) o usas `--directos`, se añaden los directos (`UULV…`) en vez de los vídeos (`UULF…`). Si quieres las dos cosas, añade el canal dos veces, una con cada dirección; cada una tendrá su propio feed suelto.
- Vale también la dirección de un vídeo del canal o la de `/channel/UC…`. Si no encuentra el canal, prueba con la dirección que empieza por `/@` o `/channel/`.
- Si todavía no tienes ningún canal de vod2pod en la lista, el script no sabe tu dirección de Tailscale; dásela la primera vez: `VOD2POD=https://TU_MAC.TU_RED.ts.net python3 anadir_canal.py …`

**Nombre de cada canal.** vod2pod llama «Videos» (o «Live streams») a todos los canales de YouTube, y Overcast copia ese título. Para que cada episodio salga como `Nombre del canal · título del vídeo`, cuando el título es genérico:

- `sincronizar_overcast.py` busca el nombre real del canal en el feed público de YouTube (sin API key, a partir del ID de la lista `UU…`/`UULF…` de la URL de vod2pod) y lo guarda como `titulo` en `~/mis-podcasts-privado/listas.json`. Solo lo consulta la primera vez: después reutiliza el que ya estaba guardado.
- `generar_feeds.py` usa ese `titulo` en lugar de «Videos» (o el autor de los episodios si vod2pod lo incluye, o vuelve a preguntar a YouTube si hiciera falta).
- Si quieres otro nombre, cambia el `titulo` de ese canal en `~/mis-podcasts-privado/listas.json`: la sincronización lo respeta.

**Enlace al vídeo.** «Go to website» en Overcast abre la web del feed (la lista), no la del vídeo. Por eso `generar_feeds.py` añade al final de las notas de cada episodio de YouTube un enlace **▶ Ver el vídeo en YouTube** que abre ese vídeo en concreto. El `<link>` de cada episodio también apunta al vídeo (vod2pod lo pone así; si faltara, se usa el `guid`, que es la misma URL).

### Un feed por cada canal de YouTube (para Overcast)

En las listas de Overcast cada episodio sale con la portada del podcast, así que en `youtube.xml` todos llevan la misma. Por eso tu Mac genera además **un feed suelto por cada canal**, en la misma ruta privada de Tailscale:

`https://TU_MAC.TU_RED.ts.net/TU_CODIGO/canales/<nombre-del-canal>.xml`

Cada uno es un podcast normal: título = nombre real del canal, portada = foto del canal, episodios con el título del vídeo (sin el nombre delante) y el enlace **▶ Ver el vídeo en YouTube** en las notas. El audio sigue saliendo de vod2pod. Tiene los últimos 50 vídeos (`EPISODIOS_POR_CANAL`).

- **Las direcciones exactas** están en `https://TU_MAC.TU_RED.ts.net/TU_CODIGO/` (apartado «Canales de YouTube, uno a uno») y en el registro: `grep canales/ /tmp/mis-podcasts-privado.log`.
- **En Overcast:** suscríbete a esos feeds sueltos, mételos en tu lista «Youtube» y quita las suscripciones antiguas de vod2pod de ese canal. Así cada episodio sale con la portada de su canal y la lista no repite nada.
- **La sincronización los reconoce:** al encontrar un `…/canales/<canal>.xml` en Overcast, usa el feed de vod2pod que hay detrás (en el registro verás `[canal] Nombre: uso su feed de vod2pod`). El canal sigue entrando en `youtube.xml` (para AntennaPod) y no se repite aunque tengas a la vez el feed suelto y el de vod2pod.
- La relación entre cada `.xml` y su feed de vod2pod se guarda en `~/mis-podcasts-privado/feeds-por-canal.json`. Cada canal conserva su dirección aunque cambie de nombre en YouTube, para no romper la suscripción. Si un canal tiene vídeos y directos, los directos van en `<canal>-directos.xml`.
- Para no generarlos, pon `FEEDS_POR_CANAL` = `0` en las variables de `com.misPodcasts.privado.plist`.

## Seguridad (el repositorio es público)

- No hay contraseñas, tokens ni correos en el repo. GitHub Actions no necesita ningún secreto.
- `sincronizar_overcast.py` **descarta los feeds privados** (direcciones `*.ts.net` de Tailscale, `localhost`, red local), así que tu Mac mini nunca aparece en `listas.json` ni en los `.xml` publicados. Para ellos usa la lista privada del apartado anterior.
- Todo lo que hay en el repo y en los `.xml` es público: la lista de podcasts que escuchas.

## Cambiar listas o podcasts a mano

Si no usas la sincronización con Overcast, edita `listas.json` (en la web de GitHub, el lápiz ✏️) y guarda. El workflow se lanza solo al guardar.

```json
{
  "nombre": "Música",
  "archivo": "musica.xml",
  "podcasts": [
    { "titulo": "El sótano", "feed": "https://api.rtve.es/api/programas/22331/audios.rss" }
  ]
}
```

- Para una lista nueva, copia un bloque y cambia `nombre` y `archivo` (sin espacios ni tildes; terminado en `.xml`).
- Un mismo podcast puede estar en varias listas.
- **Portadas:** el script elige la portada de cada lista en este orden:
  1. Una URL en `"imagen"` dentro de la lista en `listas.json`, si la pones.
  2. El archivo `portadas/<nombre>.jpg` (o `.png`) del repo, con el mismo nombre que el `.xml` de la lista (p. ej. `portadas/musica.jpg`). Para cambiar una portada, sustituye ese archivo.
  3. Si no hay archivo o la imagen está dañada, un mosaico 2×2 automático con las portadas de los 4 podcasts más recientes (`MOSAICO = False` en `generar_feeds.py` lo desactiva).
  Una lista nueva creada en Overcast usará el mosaico hasta que añadas su imagen en `portadas/`.

## Ajustes del script

Al principio de `generar_feeds.py`:

- `EPISODIOS_POR_PODCAST = 10`: episodios recientes que se cogen de cada podcast.
- `MAX_EPISODIOS_POR_LISTA = 200`: tope por lista.
- `EPISODIOS_POR_CANAL = 50`: episodios del feed suelto de cada canal de YouTube.

Los títulos de los episodios llevan delante el nombre del podcast (`El sótano · Título del episodio`) para saber de dónde viene cada uno.

## A tener en cuenta

- **Feeds de YouTube de tu Mac mini:** no se incluyen en los feeds públicos; usa la *Lista de YouTube privada*.
- Si un feed falla en una ejecución, se salta y se reintenta en la siguiente; el resto de la lista se publica igual. El detalle queda en el registro de cada ejecución en **Actions**.
- GitHub no garantiza la puntualidad exacta de los cron: a veces una ejecución se retrasa unos minutos.
- GitHub desactiva los workflows programados si el repositorio pasa **60 días sin actividad**. Si ocurre, entra en **Actions** y vuelve a habilitarlo.
- Overcast y AntennaPod revisan los feeds por su cuenta, así que un episodio nuevo puede tardar un poco más en llegarles que en aparecer en el `.xml`.
