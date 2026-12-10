# Mis podcasts

Feeds RSS propios, uno por lista temática, que se regeneran cada 30 minutos con GitHub Actions y se publican en GitHub Pages. Puedes suscribirte a las mismas URL desde Overcast y AntennaPod.

## Archivos

| Archivo | Para qué sirve |
|---|---|
| `listas.json` | Las listas y los podcasts de cada una (título + URL del feed). **Es el único archivo que tendrás que tocar.** |
| `generar_feeds.py` | Descarga los feeds y crea un `.xml` por lista en la carpeta `public/`. Solo usa Python estándar. |
| `.github/workflows/actualizar-feeds.yml` | Ejecuta el script cada 30 min y publica `public/` en GitHub Pages. |
| `sincronizar_overcast.py` | (Opcional, se ejecuta en tu Mac) Rehace `listas.json` a partir de tus listas de Overcast y lo sube. |
| `mac/com.misPodcasts.sincronizar.plist` | Plantilla para que el Mac ejecute la sincronización cada 6 horas. |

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

Con la sincronización activada, no edites `listas.json` a mano: se sobrescribe con lo que haya en Overcast. Lo único que conserva es la `imagen` de cada lista.

## Seguridad (el repositorio es público)

- No hay contraseñas, tokens ni correos en el repo. GitHub Actions no necesita ningún secreto.
- `sincronizar_overcast.py` **descarta los feeds privados** (direcciones `*.ts.net` de Tailscale, `localhost`, red local), así que tu Mac mini nunca aparece en `listas.json` ni en los `.xml` publicados. Esos feeds de YouTube suscríbelos directamente en Overcast y AntennaPod, como ahora.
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
- Opcional: añade `"imagen": "https://…/portada.jpg"` a una lista para darle portada.

## Ajustes del script

Al principio de `generar_feeds.py`:

- `EPISODIOS_POR_PODCAST = 10`: episodios recientes que se cogen de cada podcast.
- `MAX_EPISODIOS_POR_LISTA = 200`: tope por lista.

Los títulos de los episodios llevan delante el nombre del podcast (`El sótano · Título del episodio`) para saber de dónde viene cada uno.

## A tener en cuenta

- **Feeds de YouTube de tu Mac mini:** no se incluyen en los feeds públicos (ver *Seguridad*).
- Si un feed falla en una ejecución, se salta y se reintenta en la siguiente; el resto de la lista se publica igual. El detalle queda en el registro de cada ejecución en **Actions**.
- GitHub no garantiza la puntualidad exacta de los cron: a veces una ejecución se retrasa unos minutos.
- GitHub desactiva los workflows programados si el repositorio pasa **60 días sin actividad**. Si ocurre, entra en **Actions** y vuelve a habilitarlo.
- Overcast y AntennaPod revisan los feeds por su cuenta, así que un episodio nuevo puede tardar un poco más en llegarles que en aparecer en el `.xml`.
