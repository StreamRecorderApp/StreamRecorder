# core/i18n.py
"""Textos de la app en castellano o inglés.

El castellano es el idioma original: en el código las cadenas se escriben en
español y aquí se traducen al inglés cuando el idioma de la interfaz es «en».
Así los textos guardados (motivos de las plataformas, caché de perfiles, avisos
de disco...) se pueden traducir al mostrarlos sin perder el original.

`tr(texto, **vars)` sustituye los marcadores `{nombre}`. Además de traducir las
plantillas que se pasan tal cual desde el código, reconoce textos ya formateados
(«En directo, pero está en privado: ...») y traduce sus partes variables.
"""
from __future__ import annotations

import contextvars
import html as _html
import locale
import os
import re
from html.parser import HTMLParser

DEFAULT_LANG = "es"
SUPPORTED = ("es", "en")

_lang = DEFAULT_LANG
_request_lang: contextvars.ContextVar[str | None] = contextvars.ContextVar("sr_lang", default=None)


def normalize_lang(value: object) -> str | None:
    """'ES', 'es-ES', 'en_US'... -> 'es' o 'en'; None si no se reconoce."""
    code = str(value or "").strip().lower().replace("_", "-").split("-")[0]
    return code if code in SUPPORTED else None


def set_language(value: object) -> str:
    """Idioma general del motor (el que usa la app de escritorio)."""
    global _lang
    _lang = normalize_lang(value) or DEFAULT_LANG
    return _lang


def system_language() -> str:
    """Idioma inicial cuando aún no hay uno guardado: castellano si el sistema está en
    castellano; inglés en cualquier otro caso (igual que el valor por defecto de la app)."""
    name = ""
    try:
        name = locale.getlocale()[0] or ""
    except Exception:
        pass
    if not name:
        name = os.environ.get("LANG") or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or ""
    if not name:
        try:
            import ctypes
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "es" if (lang_id & 0x3FF) == 0x0A else "en"
        except Exception:
            return "en"
    low = name.lower().replace("-", "_")
    return "es" if low.startswith("es") or low.startswith("spanish") else "en"


def get_language() -> str:
    """Idioma de la petición en curso, o el general si no hay ninguna."""
    return _request_lang.get() or _lang


def set_request_language(value: object) -> contextvars.Token | None:
    """Fija el idioma de una petición (cabecera X-SR-Lang o parámetro lang)."""
    code = normalize_lang(value)
    if code is None:
        return None
    return _request_lang.set(code)


def reset_request_language(token: contextvars.Token | None) -> None:
    if token is not None:
        try:
            _request_lang.reset(token)
        except (ValueError, RuntimeError):
            pass


# --------------------------------------------------------------------- catálogo
# clave: texto en castellano (tal cual aparece en el código o ya formateado)
# valor: texto en inglés
EN: dict[str, str] = {
    # ---- general
    "Ese vídeo ya no existe.": "That video no longer exists.",
    "Esa lista ya no existe.": "That playlist no longer exists.",
    "Posición no válida.": "Invalid position.",
    "/estado — vigilancia, grabaciones y cola": "/status — watching, recordings and queue",
    "/grabar — inicia la vigilancia": "/record — starts watching",
    "/parar — pausa la vigilancia": "/stop — pauses watching",
    "/cola — renders en cola": "/queue — queued renders",
    "/modelos — cuántos canales se vigilan": "/models — how many channels are watched",
    "/ayuda — esta lista": "/help — this list",
    "Acción desconocida.": "Unknown action.",
    "Ajustes no válidos.": "Invalid settings.",
    "Ajustes guardados.": "Settings saved.",
    "Cerrando el motor.": "Shutting down the engine.",
    "El motor todavía no está listo.": "The engine isn't ready yet.",
    "El motor aún está arrancando.": "The engine is still starting.",
    "Falta la plataforma o el usuario.": "Missing platform or username.",
    "Introduce un enlace o nombre de usuario.": "Enter a link or username.",
    "No se pudo interpretar la plataforma o el usuario.": "Could not parse the platform or username.",
    "No se pudo interpretar la URL.": "Could not parse the URL.",
    "Nombre de usuario no válido.": "Invalid username.",
    "Nombre de usuario o plataforma no válido.": "Invalid username or platform.",
    "Pega una URL.": "Paste a URL.",
    "Pega una lista de modelos.": "Paste a list of models.",
    "Prioridad no válida.": "Invalid priority.",
    "El texto no parece una lista de modelos.": "The text doesn't look like a model list.",
    "No se pudo leer el YAML: {exc}": "Could not read the YAML: {exc}",
    "No hay sesiones temporales pendientes.": "No pending temporary sessions.",
    "No se encontró {user} ({plat}) en la lista.": "Could not find {user} ({plat}) in the list.",
    # ---- acceso / API
    "Destino no permitido": "Destination not allowed",
    "Origen no permitido": "Origin not allowed",
    "Token del motor requerido": "Engine token required",
    "Token incorrecto.": "Wrong token.",
    "Token del motor": "Engine token",
    "Abrir": "Open",
    "Escribe el token del motor para abrir el panel. Está en <code>.engine_token</code> dentro de la carpeta de datos (o es el <code>SR_ENGINE_TOKEN</code> que hayas configurado).":
        "Enter the engine token to open the panel. It's in <code>.engine_token</code> inside the data folder (or it's the <code>SR_ENGINE_TOKEN</code> you configured).",
    "la plataforma tardó demasiado en responder (se reintenta en la siguiente vuelta)":
        "the platform took too long to respond (it will be retried on the next round)",
    "sin conexión con la plataforma ({kind}); se reintenta en la siguiente vuelta":
        "no connection to the platform ({kind}); it will be retried on the next round",
    "alta": "high",
    "normal": "normal",
    "baja": "low",
    # ---- vigilancia / grabación
    "Vigilancia y grabación iniciadas.": "Watching and recording started.",
    "Vigilancia detenida.": "Watching stopped.",
    " {n} grabación(es) cerrándose; pasarán a la cola de render.":
        " {n} recording(s) closing; they'll go to the render queue.",
    "Modo solo desactivado: se vuelven a vigilar todos.": "Focus mode off: all models are watched again.",
    "{user} ({plat}) pausado.{tail}": "{user} ({plat}) paused.{tail}",
    " Se detuvo su grabación y se está renderizando.": " Its recording was stopped and is rendering.",
    "{user} ({plat}) se vuelve a vigilar.": "{user} ({plat}) will be watched again.",
    "Modo solo: se vigila únicamente a {user}": "Focus mode: only {user} is watched",
    " y {n} más.": " and {n} more.",
    "{user} sale del modo solo.": "{user} leaves focus mode.",
    " Se vuelven a vigilar todos.": " All models are watched again.",
    "{user}: prioridad {label}.": "{user}: {label} priority.",
    "Te avisaré cuando {user} ({plat}) se conecte.": "I'll notify you when {user} ({plat}) goes live.",
    "Aviso desactivado para {user}.": "Notifications off for {user}.",
    "Ajustes de {user} guardados.": "Settings for {user} saved.",
    "Quitado {user} ({plat}) de {where}.": "Removed {user} ({plat}) from {where}.",
    "{user} ({plat}) ya está en {existing}.": "{user} ({plat}) is already in {existing}.",
    "Añadido {user} ({plat}).": "Added {user} ({plat}).",
    " En modo solo.": " In focus mode.",
    "Añadidos {added} modelo(s).": "Added {added} model(s).",
    " {skipped} ya estaban y no se tocaron.": " {skipped} were already there and were left untouched.",
    "Encoladas {n} sesiones para renderizar.": "Queued {n} sessions for rendering.",
    "Encoladas {n} sesiones temporales para renderizar.": "Queued {n} temporary sessions for rendering.",
    "No hay sesiones temporales pendientes por encolar.": "There are no pending temporary sessions to queue.",
    "Introduce un enlace o nombre de usuario": "Enter a link or username",
    "No se pudo interpretar la plataforma o el usuario": "Could not parse the platform or username",
    "Aviso: {username} ({platform}) ya está registrado en {existing}.":
        "Warning: {username} ({platform}) is already registered in {existing}.",
    "Nombre de usuario o plataforma no válido": "Invalid username or platform",
    "Añadido {username} ({platform}) a models.yaml.": "Added {username} ({platform}) to models.yaml.",
    "{user} ({plat}) pausado: no se vigilará.": "{user} ({plat}) paused: it won't be watched.",
    "Aviso desactivado para {user} ({plat}).": "Notifications off for {user} ({plat}).",
    " (Ojo: los avisos de directo están desactivados en Ajustes.)":
        " (Note: live notifications are turned off in Settings.)",
    " La grabación en curso terminará cuando acabe el directo.":
        " The current recording will end when the stream ends.",
    "Aviso de prueba enviado: debería aparecer en la esquina de la pantalla.":
        "Test notification sent: it should appear in the corner of the screen.",
    "Los avisos de Windows solo funcionan en StreamRecorderStudio.exe.":
        "Windows notifications only work in StreamRecorderStudio.exe.",
    "error desconocido": "unknown error",
    'Vídeo descartado': 'Video discarded',
    ' Se guardó en {dest}.': ' Saved in {dest}.',
    "Vídeo ({n})": "Video ({n})",
    "Fotos públicas ({n})": "Public photos ({n})",
    "Mujer": "Woman", "Hombre": "Man", "Pareja": "Couple", "Trans": "Trans",
    "Así se verán los avisos.": "This is how notifications will look.",
    "Aviso de prueba enviado.": "Test notification sent.",
    "No se pudo obtener el enlace del directo.": "Could not get the live link.",
    "Esa grabación ya no está en directo.": "That recording is no longer live.",
    "Plataforma no soportada: {platform_name}.": "Unsupported platform: {platform_name}.",
    "{username} ya se está grabando.": "{username} is already being recorded.",
    "Esa sesión ya está abierta.": "That session is already open.",
    "Esperando a que {username} esté en directo...": "Waiting for {username} to go live...",
    "Grabando {username} ({platform_name})...": "Recording {username} ({platform_name})...",
    # ---- avisos / estado
    "Vídeo listo": "Video ready",
    "Poco espacio en disco": "Low disk space",
    "En directo": "Live",
    "{username} ({platform_name}) está emitiendo. Grabando.":
        "{username} ({platform_name}) is live. Recording.",
    "Grabación pausada por poco espacio (mínimo {min_free:.0f} GB): ":
        "Recording paused because of low disk space (minimum {min_free:.0f} GB): ",
    "{drive} ({label}): {gb:.1f} GB libres": "{drive} ({label}): {gb:.1f} GB free",
    "grabaciones": "recordings",
    "temporales": "temporary",
    "Grabaciones": "Recordings",
    "Temporales": "Temporary",
    "fuera del horario de grabación ({start}–{end})": "outside the recording schedule ({start}–{end})",
    "Grabación en pausa: {schedule_paused}": "Recording paused: {schedule_paused}",
    # ---- ajustes
    "no se pudo usar la carpeta de {label} «{val}»": "could not use the {label} folder «{val}»",
    "no existe ffmpeg en «{ff}»": "there is no ffmpeg at «{ff}»",
    "la dirección del {label} debe empezar por http:// o https://":
        "the {label} address must start with http:// or https://",
    "no son direcciones IP de DNS válidas: {bad}": "not valid DNS IP addresses: {bad}",
    "el horario de grabación tenía la misma hora de inicio y fin; se desactivó":
        "the recording schedule had the same start and end time; it was turned off",
    " Arranque con Windows activado.": " Start with Windows enabled.",
    " Arranque con Windows desactivado.": " Start with Windows disabled.",
    " Ojo: {warnings} (se mantiene la ruta anterior).": " Warning: {warnings} (the previous path is kept).",
    "Actualizando panel… (error temporal, se reintenta solo)":
        "Refreshing panel… (temporary error, retrying automatically)",
    # ---- render
    "Trabajando": "Working",
    "Trabajando NVENC": "Working NVENC",
    "Trabajando • {pct}%": "Working • {pct}%",
    "Trabajando: --:--": "Working: --:--",
    "Trabajando: {elapsed}": "Working: {elapsed}",
    "En cola": "Queued",
    "{done} renderizado de {total}": "{done} rendered of {total}",
    "{done} renderizado": "{done} rendered",
    " · quedan ~{left}": " · about {left} left",
    "Renderizando": "Rendering",
    "Uniendo sin recodificar": "Merging without re-encoding",
    "Uniendo fragmentos": "Merging fragments",
    "Guardando archivo": "Saving file",
    "Analizando": "Analyzing",
    "Preparando…": "Preparing…",
    "Vídeo final: {dur}": "Final video: {dur}",
    "En espera de turno": "Waiting for a slot",
    "Uniendo": "Merging",
    "Finalizando": "Finishing",
    "En cola para unir {pieces} trozos": "Queued to merge {pieces} parts",
    "En cola para finalizar": "Queued to finish",
    "Comprobando unión...": "Checking merge...",
    "Cerrando vídeo...": "Closing video...",
    "Uniendo {pieces} trozos...": "Merging {pieces} parts...",
    "Uniendo vídeo...": "Merging video...",
    "{pieces} trozos · {total}": "{pieces} parts · {total}",
    "{verb}: {elapsed}": "{verb}: {elapsed}",
    "Sesión en cola #{n}": "Queued session #{n}",
    # ---- biblioteca
    "No se puede leer (puede estar dañado)": "Can't be read (it may be damaged)",
    "Dura menos de 1 minuto": "Shorter than 1 minute",
    "Sin sonido": "No sound",
    "Imagen casi negra": "Almost black image",
    "Ese vídeo está pendiente de unirse con otro trozo; espera a que termine.":
        "That video is waiting to be merged with another part; wait until it finishes.",
    "Faltan el inicio y el fin del recorte.": "The trim start and end are missing.",
    "El recorte tiene que durar al menos 1 segundo.": "The clip must be at least 1 second long.",
    "ffmpeg no pudo recortar: {err}": "ffmpeg could not trim: {err}",
    "No se pudo recortar: {exc}": "Could not trim: {exc}",
    "Recorte guardado ({dur}).": "Clip saved ({dur}).",
    "No se pudo escribir la lista: {exc}": "Could not write the playlist: {exc}",
    "Lista exportada a {dest}": "Playlist exported to {dest}",
    "Ese vídeo ya no existe o no es de la app.": "That video no longer exists or isn't from the app.",
    "No se pudo: {exc}": "Could not: {exc}",
    # ---- listas de reproducción
    "Escribe un nombre para la lista.": "Write a name for the playlist.",
    "Ya hay una lista «{name}».": "There's already a playlist «{name}».",
    "Lista «{name}» creada": "Playlist «{name}» created",
    " con {n} vídeo(s).": " with {n} video(s).",
    "Lista «{name}» borrada (los vídeos no se tocan).": "Playlist «{name}» deleted (the videos are untouched).",
    "Escribe el nuevo nombre.": "Write the new name.",
    "Lista renombrada a «{new_name}».": "Playlist renamed to «{new_name}».",
    "Añadido(s) {n} a «{name}»": "Added {n} to «{name}»",
    " ({skipped} ya estaban).": " ({skipped} were already there).",
    "Quitado(s) {n} de «{name}».": "Removed {n} from «{name}».",
    # ---- compresión
    "Ya hay una compresión en marcha.": "A compression is already running.",
    "No hay vídeos que comprimir con esos criterios.": "No videos to compress with those criteria.",
    "Comprimiendo {n} vídeo(s) con {codec}.": "Compressing {n} video(s) with {codec}.",
    "No hay nada que parar.": "There's nothing to stop.",
    "Compresión detenida: se conserva lo ya hecho.": "Compression stopped: what's done is kept.",
    "{src}: la duración no cuadra ({new} ≠ {old} s)": "{src}: duration mismatch ({new} ≠ {old} s)",
    # ---- telegram
    "Vigilancia {state} · {active} grabación(es) activa(s){note}":
        "Watching {state} · {active} active recording(s){note}",
    "en marcha": "running",
    "parada": "stopped",
    "La vigilancia ya está en marcha.": "Watching is already running.",
    "La vigilancia ya estaba parada.": "Watching was already stopped.",
    "Vigilancia parada: las grabaciones en curso se cierran y se encolan.":
        "Watching stopped: current recordings close and are queued.",
    "Cola de render: {n} vídeo(s).": "Render queue: {n} video(s).",
    "{n} canal(es) en vigilancia.": "{n} channel(s) being watched.",
    "No autorizado en este chat (id: {chat_id}).": "Not authorized in this chat (id: {chat_id}).",
    # ---- perfiles
    "Chaturbate no devolvió el perfil.": "Chaturbate didn't return the profile.",
    "Chaturbate no encuentra esa sala.": "Chaturbate can't find that room.",
    "Chaturbate no devolvió el perfil (HTTP {status}).": "Chaturbate didn't return the profile (HTTP {status}).",
    "No se pudo leer el perfil de Stripchat.": "Could not read the Stripchat profile.",
    "Stripchat no encuentra a esa modelo.": "Stripchat can't find that model.",
    "Stripchat no devolvió el perfil (HTTP {status}).": "Stripchat didn't return the profile (HTTP {status}).",
    "No se encontró el perfil en la página de Stripchat.": "The profile wasn't found on the Stripchat page.",
    "AmateurTV no encuentra esa sala.": "AmateurTV can't find that room.",
    "AmateurTV no respondió (red o bloqueo).": "AmateurTV didn't respond (network or block).",
    "AmateurTV no devolvió el perfil (HTTP {status}).": "AmateurTV didn't return the profile (HTTP {status}).",
    "Esta plataforma no ofrece un perfil público que se pueda leer.":
        "This platform doesn't offer a public profile that can be read.",
    "La plataforma está limitando las peticiones; se reintentará más tarde.":
        "The platform is rate limiting; it will be retried later.",
    "No se pudo descargar el perfil ({kind}).": "Could not download the profile ({kind}).",
    "Le interesan": "Interested in",
    "Intereses": "Interests",
    "Lo que ofrece": "What they offer",
    "Sin directo": "Offline",
    "En público": "Public",
    "En privado": "Private",
    "Oculto": "Hidden",
    "Ausente": "Away",
    "Con contraseña": "Password protected",
    "Show de pago": "Paid show",
    "En grupo": "Group",
    "Sí ({cost} tokens)": "Yes ({cost} tokens)",
    "Sí": "Yes",
    "Vídeo público": "Public video",
    "Fotos públicas": "Public photos",
    "Vista previa pública": "Public preview",
    "Vídeo": "Video",
    "Foto": "Photo",
    "Foto ({i}/{n})": "Photo ({i}/{n})",
    # ---- plataformas (motivos guardados)
    "En directo, pero está en privado: no hay emisión pública que grabar":
        "Live, but in a private show: there's no public stream to record",
    "En directo por EasyStream, pero la API no da el identificador de la emisión":
        "Live on EasyStream, but the API doesn't provide the stream identifier",
    "En directo, pero AmateurTV cifra la emisión sin clave pública: no se puede grabar":
        "Live, but AmateurTV encrypts the stream without a public key: it can't be recorded",
    "En directo, pero no se pudo leer la lista de emisión de AmateurTV (red o bloqueo)":
        "Live, but AmateurTV's stream playlist couldn't be read (network or block)",
    "En directo, pero AmateurTV no publicó un enlace de emisión grabable":
        "Live, but AmateurTV didn't publish a recordable stream link",
    "En directo, pero la emisión no está disponible ahora mismo ({why})":
        "Live, but the stream isn't available right now ({why})",
    "En directo, pero solo se puede ver {media}: no se puede grabar":
        "Live, but only {media} can be watched: it can't be recorded",
    "En directo, pero AmateurTV no ofrece la emisión (el show puede haber terminado o estar en privado)":
        "Live, but AmateurTV isn't offering the stream (the show may have ended or be private)",
    "CamSoda bloquea el acceso automático (Cloudflare): no se puede comprobar ni grabar":
        "CamSoda blocks automated access (Cloudflare): it can't be checked or recorded",
    # ---- nombres de idiomas
    "inglés": "English", "español": "Spanish", "italiano": "Italian", "francés": "French",
    "alemán": "German", "portugués": "Portuguese", "ruso": "Russian", "ucraniano": "Ukrainian",
    "polaco": "Polish", "rumano": "Romanian", "neerlandés": "Dutch", "checo": "Czech",
    "húngaro": "Hungarian", "turco": "Turkish", "japonés": "Japanese", "coreano": "Korean",
    "chino": "Chinese", "árabe": "Arabic", "hebreo": "Hebrew", "sueco": "Swedish",
    "noruego": "Norwegian", "danés": "Danish", "finés": "Finnish", "griego": "Greek",
    "búlgaro": "Bulgarian", "serbio": "Serbian", "croata": "Croatian", "eslovaco": "Slovak",
    "lituano": "Lithuanian", "letón": "Latvian", "estonio": "Estonian", "tailandés": "Thai",
    "vietnamita": "Vietnamese", "indonesio": "Indonesian", "tagalo": "Tagalog", "hindi": "Hindi",
    # ---- errores del motor (mensajes del lanzador de escritorio)
    "El puerto {port} está ocupado por otro programa (¿la versión antigua de StreamRecorder abierta?). Ciérrala y pulsa Reintentar.":
        "Port {port} is in use by another program (is the old StreamRecorder version open?). Close it and press Retry.",
    "No se encontró el motor: {err}": "The engine wasn't found: {err}",
    "El motor se ha detenido inesperadamente (código {code}).{detail} Revisa logs/engine.log y pulsa Reintentar.":
        "The engine stopped unexpectedly (code {code}).{detail} Check logs/engine.log and press Retry.",
    " Dice: {detail}": " It says: {detail}",
    "desconocido": "unknown",
    "No se pudo arrancar el motor: {err}": "The engine couldn't be started: {err}",
    # ---- bandeja del sistema
    "Abrir StreamRecorder": "Open StreamRecorder",
    "Iniciar / detener vigilancia": "Start / stop watching",
    "Salir (detiene grabaciones)": "Quit (stops recordings)",
    "StreamRecorder · vigilancia parada": "StreamRecorder · watching stopped",
    "StreamRecorder · {n} grabando": "StreamRecorder · {n} recording",
    "StreamRecorder · vigilando": "StreamRecorder · watching",
    '(MAYÚSCULAS),': '(UPPERCASE),',
    '(tal cual),': '(as is),',
    ', te avisará.': ', it will notify you.',
    '. Todo lo demás se escribe tal cual (_, [, ], -, espacios...); solo se sustituyen los caracteres que Windows no admite en un nombre de archivo.': ". Everything else is written as is (_, [, ], -, spaces...); only characters Windows doesn't allow in a file name are replaced.",
    '=== StreamRecorder iniciado (Ctrl+C para detener) ===': '=== StreamRecorder started (Ctrl+C to stop) ===',
    'AV1 — el que menos ocupa, menos compatible': 'AV1 — smallest size, least compatible',
    'Abrir con Windows': 'Open with Windows',
    'Abrir en el reproductor de Windows': 'Open in the Windows player',
    'Acción al terminar cada vídeo': 'Action when each video finishes',
    'Actualizar': 'Refresh',
    'Actualizar ahora': 'Update now',
    'Ajustes': 'Settings',
    'Al abrir la app, la vigilancia': 'When the app opens, watching',
    'Auto-actualizar (4s)': 'Auto-refresh (4s)',
    'Avisar cuando un modelo con campana se conecta': 'Notify when a model with a bell goes live',
    'Avisar cuando un vídeo final está listo': 'Notify when a final video is ready',
    'Avisos y ventana': 'Notifications and window',
    'Añadir': 'Add',
    'Añadir modelo o enlace': 'Add model or link',
    'Biblioteca': 'Library',
    'Borra vídeos finales de la carpeta de grabaciones (los de la app: nombre clásico o personalizado, también los antiguos). Se revisa cada 10 min. Desactivada con 0.': "Deletes final videos from the recordings folder (the app's own: classic or custom names, old ones too). Checked every 10 min. Off with 0.",
    'Borrar vídeos de más de': 'Delete videos older than',
    'Bot de Telegram (token)': 'Telegram bot (token)',
    'Buscar temporales': 'Find temporary files',
    'Calidad de grabación': 'Recording quality',
    'Cargando tus vídeos…': 'Loading your videos…',
    'Carpeta de grabaciones (vídeos finales)': 'Recordings folder (final videos)',
    'Carpeta de temporales (segmentos mientras graba)': 'Temporary folder (segments while recording)',
    'Chat autorizado de Telegram': 'Authorized Telegram chat',
    'Cola de render': 'Render queue',
    'Cola de render vacía': 'Render queue empty',
    'Cola NVENC': 'NVENC queue',
    'Cola NVENC vacía': 'NVENC queue empty',
    'Comando propio que se ejecuta cuando un vídeo final está listo (vacío = nada). Marcadores: {path}, {dir}, {name}, {model}, {platform}. Su salida se guarda en': 'Custom command run when a final video is ready (empty = nothing). Placeholders: {path}, {dir}, {name}, {model}, {platform}. Its output is saved in',
    'Como estaba al cerrar': 'As it was when closed',
    'Como máximo 1080p': 'Up to 1080p',
    'Como máximo 480p': 'Up to 480p',
    'Como máximo 720p': 'Up to 720p',
    'Comprobar los canales cada': 'Check channels every',
    'Crea un bot con @BotFather y pega aquí su token para controlar la app desde el móvil (/estado, /grabar, /parar, /cola). Vacío = desactivado. Se aplica al reiniciar el motor.': 'Create a bot with @BotFather and paste its token here to control the app from your phone (/estado, /grabar, /parar, /cola). Empty = off. Applied when the engine restarts.',
    'Cuerpo JSON del webhook': 'Webhook JSON body',
    'Códec (GPU)': 'Codec (GPU)',
    'Códec (NVENC)': 'Codec (NVENC)',
    'Decodificación al recodificar': 'Decoding when re-encoding',
    'Descartar vídeos finales de menos de': 'Discard final videos shorter than',
    'El mayor bitrate anunciado': 'The highest announced bitrate',
    'El motor y sus ffmpeg corren por debajo de lo normal: grabando o uniendo no compiten con el juego. Se aplica al reiniciar el motor.': "The engine and its ffmpeg run below normal priority: recording or merging doesn't compete with games. Applied when the engine restarts.",
    'El renderizado funciona siempre, aunque la vigilancia esté detenida. Las sesiones sin renderizar de la carpeta temporal se encolan solas cada 45 s, o al pulsar': 'Rendering always works, even when watching is stopped. Unrendered sessions in the temporary folder queue themselves every 45 s, or when you press',
    'Empieza activa': 'Starts active',
    'Empieza detenida': 'Starts stopped',
    'Espacio: pausa · ←/→: ±10 s · ↑/↓: volumen · F: pantalla completa · N/P: siguiente/anterior · Esc: cerrar': 'Space: pause · ←/→: ±10 s · ↑/↓: volume · F: fullscreen · N/P: next/previous · Esc: close',
    'Este vídeo no se puede reproducir dentro de la app (probablemente es H.265 y Windows no tiene las': "This video can't play inside the app (it's probably H.265 and Windows doesn't have the",
    'Extensiones de vídeo HEVC': 'HEVC Video Extensions',
    'GB (borra los más antiguos)': 'GB (deletes the oldest)',
    'GB libres': 'GB free',
    'GPU (automático)': 'GPU (automatic)',
    'Grabación': 'Recording',
    'Grabación y disco': 'Recording and disk',
    'Grabando': 'Recording',
    'Grabar solo dentro de un horario': 'Only record within a schedule',
    'Guardar ajustes': 'Save settings',
    'Guardar cada modelo en su propia carpeta': 'Save each model in its own folder',
    'H.264 — máxima compatibilidad': 'H.264 — maximum compatibility',
    'H.265 / HEVC — ~30-50% menos espacio': 'H.265 / HEVC — ~30-50% less space',
    'Horario de grabación (de–a)': 'Recording schedule (from–to)',
    'Incluir en el modo solo las modelos nuevas': 'Include new models in focus mode',
    'Iniciar vigilancia y grabación': 'Start watching and recording',
    'La X de la ventana minimiza a la bandeja (salir desde el icono de la bandeja)': 'The window X minimizes to the tray (quit from the tray icon)',
    'La mejor resolución disponible': 'The best available resolution',
    'Las rutas nuevas se aplican a las siguientes grabaciones y renders; lo que ya está en marcha sigue donde estaba.': "New paths apply to the next recordings and renders; what's already running stays where it was.",
    'Limpieza automática': 'Automatic cleanup',
    'Limpieza desactivada.': 'Cleanup off.',
    'Los vídeos que ya tienes no se mueven.': "Videos you already have aren't moved.",
    'Marca de agua en el vídeo final': 'Watermark on the final video',
    'Marcadores:': 'Placeholders:',
    'Marcadores: {title}, {message}, {target}, {model}, {platform}, {time}. Por defecto, el formato de Discord.': 'Placeholders: {title}, {message}, {target}, {model}, {platform}, {time}. Default: Discord format.',
    'Miniatura:': 'Thumbnail:',
    'Modelos / URLs vigiladas (': 'Watched models / URLs (',
    'Mostrar más': 'Show more',
    'Máximo por modelo': 'Maximum per model',
    'No hay modelos configuradas': 'No models configured',
    'No se comprueba ningún canal. El renderizado sigue funcionando.': 'No channel is being checked. Rendering keeps working.',
    'Nombre del vídeo final': 'Final video name',
    'Pausar la grabación si quedan menos de': 'Pause recording if less than',
    'Postproceso de vídeos': 'Video post-processing',
    'Prioridad baja del motor (no quitar fps a juegos)': "Low engine priority (don't steal FPS from games)",
    'Probar aviso': 'Test notification',
    'Procesador (CPU)': 'Processor (CPU)',
    'Proxy para las conexiones salientes': 'Proxy for outgoing connections',
    'Puede cruzar la medianoche (23:00–08:00). Fuera del horario no se empiezan grabaciones nuevas; las que ya están en marcha siguen hasta que la emisión termina.': 'It can cross midnight (23:00–08:00). Outside the schedule no new recordings start; the ones already running continue until the stream ends.',
    'Recodificar (cola de render y «comprimir» de la biblioteca) decodifica en la GPU y deja el procesador libre: un minuto de vídeo pasa de ~63 s de CPU a ~0,4 s. Unir sin recodificar no usa ni una cosa ni la otra.': 'Re-encoding (render queue and library «compress») decodes on the GPU and leaves the CPU free: one minute of video goes from ~63 s of CPU to ~0.4 s. Merging without re-encoding uses neither one nor the other.',
    'Recodificar (cola NVENC y «comprimir» de la biblioteca) decodifica en la GPU y deja el procesador libre: un minuto de vídeo pasa de ~63 s de CPU a ~0,4 s. Unir sin recodificar no usa ni una cosa ni la otra.': 'Re-encoding (NVENC queue and library «compress») decodes on the GPU and leaves the CPU free: one minute of video goes from ~63 s of CPU to ~0.4 s. Merging without re-encoding uses neither one nor the other.',
    'Red y avisos': 'Network and notifications',
    'Registro': 'Log',
    'Registro (lo más reciente arriba)': 'Log (newest first)',
    'Reiniciar una grabación si no llegan segmentos en': 'Restart a recording if no segments arrive in',
    'Renderizado': 'Rendering',
    'Ruta de ffmpeg.exe': 'ffmpeg.exe path',
    'Rutas y comprobación': 'Paths and checking',
    'Se aplica a los siguientes renders. Los trozos con códec distinto no se unen entre sí.': "Applies to the next renders. Parts with a different codec aren't merged together.",
    'Se comprueba después de unir los cortes. 0 = no descartar nunca.': 'Checked after merging the cuts. 0 = never discard.',
    'Se comprueba en la unidad de grabaciones y en la de temporales. 0 = no comprobar.': "Checked on the recordings drive and the temporary one. 0 = don't check.",
    'Servidores DNS para las descargas': 'DNS servers for downloads',
    'Sesión': 'Session',
    'Si la variante elegida no da segmentos, se prueba la siguiente y se avisa en el log.': 'If the chosen variant gives no segments, the next one is tried and the log is notified.',
    'Si pegas una URL completa, se detecta la plataforma automáticamente. Si ya está en': "If you paste a full URL, the platform is detected automatically. If it's already in",
    'Sin grabaciones activas ahora mismo': 'No active recordings right now',
    'Solo avisos y errores': 'Warnings and errors only',
    'Solo disponible al usar StreamRecorderStudio.exe.': 'Only available when using StreamRecorderStudio.exe.',
    'StreamRecorder — Estado y Modelos': 'StreamRecorder — Status and Models',
    'StreamRecorder — Panel': 'StreamRecorder — Panel',
    'Terminados recientemente': 'Recently finished',
    'Texto discreto en la esquina inferior derecha. Vacío = sin marca. Al ponerla, el vídeo se recodifica al unirlo (tarda más que la unión instantánea).': 'Discreet text in the bottom-right corner. Empty = no watermark. When set, the video is re-encoded when merged (slower than instant merging).',
    'Todavía no ha terminado ningún render en esta sesión de la app.': 'No render has finished yet in this app session.',
    'Une sin recodificar los vídeos de un mismo directo que se cortó (reconexiones, reinicios de la app). 0 = no unir.': "Merges without re-encoding the videos of the same stream that got cut (reconnections, app restarts). 0 = don't merge.",
    'Unir cortes del mismo modelo si están separados menos de': "Merge cuts from the same model if they're less than",
    'Vacío = conexión directa. Proxy HTTP o HTTPS para las plataformas, la búsqueda de perfiles y las descargas. Se aplica al reiniciar el motor.': 'Empty = direct connection. HTTP or HTTPS proxy for platforms, profile lookups and downloads. Applied when the engine restarts.',
    'Vacío = desactivado. Recibe los mismos avisos que la app (en directo, vídeo listo, poco espacio...). Sirve cualquier URL que acepte JSON: Discord, ntfy, Telegram...': 'Empty = off. Receives the same notifications as the app (live, video ready, low disk...). Any URL that accepts JSON works: Discord, ntfy, Telegram...',
    'Vacío = el bot contesta a cualquier chat. Con un id fijado, a los demás les responde «No autorizado». Escribe al bot y te dirá el id si no coincide.': "Empty = the bot replies to any chat. With an id set, others get «Not authorized». Message the bot and it will tell you the id if it doesn't match.",
    'Vacío = los del sistema. Si el DNS de tu red tarda o falla (errores «HTTP 0» en Chaturbate), pon aquí servidores que respondan, separados por comas. Se aplica al reiniciar el motor.': 'Empty = the system ones. If your network DNS is slow or fails («HTTP 0» errors on Chaturbate), put responsive servers here, separated by commas. Applied when the engine restarts.',
    'Vigilancia y grabación detenidas': 'Watching and recording stopped',
    'Vigilante de atascos: corta la grabación, conserva lo grabado y la reabre al momento si sigue en directo. 0 = desactivado.': "Stall watchdog: cuts the recording, keeps what's recorded and reopens it immediately if the stream is still live. 0 = off.",
    'Vista': 'View',
    'Vídeo final': 'Final video',
    'Webhook de los avisos': 'Notifications webhook',
    '[i] Lista de modelos migrada a models.yaml (el urls.txt original queda en urls.txt.bak)': '[i] Model list migrated to models.yaml (the original urls.txt is kept as urls.txt.bak)',
    '[i] Prioridad del motor bajada (por debajo de lo normal) para no quitar fps a otros programas': "[i] Engine priority lowered (below normal) so it doesn't steal FPS from other programs",
    '[~] Vigilancia y grabación en pausa (pulsa Iniciar en el panel).': '[~] Watching and recording paused (press Start in the panel).',
    'días': 'days',
    'minutos': 'minutes',
    'segundos': 'seconds',
    'se añade solo. Vacío = nombre clásico.': 'is added automatically. Empty = classic name.',
    'y': 'and',
    'Último': 'Last',
    'Anterior (P)': 'Previous (P)',
    'Borrar vídeo': 'Delete video',
    'Cerrar (Esc)': 'Close (Esc)',
    'Mostrar en la carpeta': 'Show in folder',
    'Siguiente (N)': 'Next (N)',
    'Buscar modelo…': 'Search model…',
    'Filtrar por modelo…': 'Filter by model…',
    'ej.: mover el vídeo a otra carpeta o subirlo': 'e.g. move the video to another folder or upload it',
    'https://chaturbate.com/usuario o usuario': 'https://chaturbate.com/username or username',
    'se descubre al escribir al bot': 'discovered by messaging the bot',
    'Tiempo desde el último segmento recibido': 'Time since the last received segment',
    'Velocidad': 'Speed',
    '{drive}: {gb} GB libres': '{drive}: {gb} GB free',
    'Grabaciones: {path}': 'Recordings: {path}',
    '[i] Lista de modelos: {path}': '[i] Model list: {path}',
    '[i] Panel web: {url}': '[i] Web panel: {url}',
    'Une cortes separados menos de {gap} min, descarta vídeos de menos de {min} s. Se cambia en': 'Merges cuts less than {gap} min apart, discards videos shorter than {min} s. Changed in',
    'No hay vídeos que coincidan.': 'No videos match.',
    'No se pudo cargar la biblioteca.': "Couldn't load the library.",
    'Con estos valores no se borraría ningún vídeo ahora mismo.': 'No video would be deleted with these values right now.',
    'No se pudo borrar.': "Couldn't delete.",
    'No se pudo calcular la vista previa.': "Couldn't calculate the preview.",
    'No se pudo completar la acción.': "Couldn't complete the action.",
    'Vigilancia y grabación activas': 'Watching and recording active',
    'Comprobando {n} canal(es) · {active} grabando ahora': 'Checking {n} channel(s) · {active} recording now',
    'Detener vigilancia y grabación': 'Stop watching and recording',
    'No se comprueba ningún canal. El renderizado sigue funcionando{closing}.': 'No channel is being checked. Rendering keeps working{closing}.',
    ' · {n} grabación(es) cerrándose': ' · {n} recording(s) closing',
    'Pausado': 'Paused',
    'No grabable': 'Not recordable',
    'En espera (límite)': 'Waiting (limit)',
    'Fuera del modo solo': 'Out of focus mode',
    'Vigilando': 'Watching',
    'En pausa': 'Paused',
    '<div class="muted">Cargando…</div>': '<div class="muted">Loading…</div>',
    '<div class="muted">No hay vídeos que coincidan.</div>': '<div class="muted">No videos match.</div>',
    '<div class="muted">No se pudo cargar la biblioteca.</div>': '<div class="muted">Could not load the library.</div>',
    'Sin vista previa': 'No preview',
    'Reproducir aquí': 'Play here',
    '[+] Grabando: {name}': '[+] Recording: {name}',
    '{head} | Grabando ({n}): {names}': '{head} | Recording ({n}): {names}',
    '[~] Límite de {limit} grabaciones: se corta {victim} para grabar a {username} (más prioridad).': '[~] Recording limit of {limit}: stopping {victim} to record {username} (higher priority).',
    '[>] Captura finalizada ({n} segs) -> Cola de render: {name}': '[>] Capture finished ({n} segs) -> Render queue: {name}',
    '[i] Sin segmentos reales en {name}, limpiando temporal.': '[i] No real segments for {name}, cleaning up temporary files.',
    '\n--- Estado [{now}] | Grabando: {n} | Cola de render: {queued} ---': '\n--- Status [{now}] | Recording: {n} | Render queue: {queued} ---',
    '[~] Modo solo: {names}': '[~] Focus mode: {names}',
    '[~] Vigilando {n} canal(es)': '[~] Watching {n} channel(s)',
    '[!] Error durante la captura de {name}: {exc}': '[!] Error while capturing {name}: {exc}',
    '[!] Error en postproceso (unir/descartar): {exc}': '[!] Post-processing error (merge/discard): {exc}',
    '[-] Limpieza automática: {deleted} vídeo(s) borrados, {freed} GB liberados': '[-] Automatic cleanup: {deleted} video(s) deleted, {freed} GB freed',
    '[!] Error en la limpieza automática: {exc}': '[!] Automatic cleanup error: {exc}',
    '[i] Prioridad del motor bajada ({applied}) para no quitar fps a otros programas': "[i] Engine priority lowered ({applied}) so it doesn't steal FPS from other programs",
    ' (escucha en toda la red)': ' (listening on the whole network)',
    '\n[i] Deteniendo StreamRecorder...': '\n[i] Stopping StreamRecorder...',
    '[~] Grabación cerrada para dejar sitio a una modelo de más prioridad: {name}': '[~] Recording stopped to make room for a higher-priority model: {name}',
    '[!] Error en el render de {name}: {exc}': '[!] Render error for {name}: {exc}',
    '[!] Puesto de render {slot} reiniciado tras un error: {exc}': '[!] Render slot {slot} restarted after an error: {exc}',
    '[Render] Recuperadas {n} sesión(es) de temporales: {names}': '[Render] Recovered {n} temporary session(s): {names}',
    '[Render] Error al revisar temporales: {exc}': '[Render] Error while checking temporary sessions: {exc}',
    '[!] Vigilante: {key} lleva {secs}s sin segmentos nuevos': '[!] Watchdog: {key} has had no new segments for {secs}s',
    '[~] Grabación en pausa: {note}.': '[~] Recording paused: {note}.',
    'ninguno': 'none',
    "[!] Sin conector para plataforma '{platform}' ({username})": "[!] No connector for platform '{platform}' ({username})",
    '[!] Grabación atascada, se cierra y se reintenta: {name}': '[!] Recording stalled, closing and retrying: {name}',
    '[!] No se pudo descargar la foto de {user}: {exc}': '[!] Could not download the photo for {user}: {exc}',
    '[!] {reason}. Se deja de comprobar {platform} un rato.': '[!] {reason}. Stopping checks for {platform} for a while.',
    '[!] Error comprobando {username} ({platform}): {reason}': '[!] Error checking {username} ({platform}): {reason}',
    '[!] {username} ({platform}): {reason}': '[!] {username} ({platform}): {reason}',
    '[i] Grabación detenida (modelo en pausa): {name}': '[i] Recording stopped (model paused): {name}',
    '[i] Grabación interrumpida al cerrar: {name}': '[i] Recording interrupted on shutdown: {name}',
    '[!] No se pudieron guardar las etiquetas de {user}: {exc}': '[!] Could not save the tags for {user}: {exc}',
    '[i] {username} ({platform}) no está emitiendo en público ahora mismo.': '[i] {username} ({platform}) is not streaming publicly right now.',
    ' (fallo nº {n})': ' (failure #{n})',
    '[!] Visor en directo ({label}): fallo en {slot}: {detail}{extra}': '[!] Live viewer ({label}): failure in {slot}: {detail}{extra}',
    '[!] Visor en directo ({label}): no se pudo servir la {slot} tras 15 intentos ({why})': '[!] Live viewer ({label}): could not serve {slot} after 15 attempts ({why})',
    '[i] Visor en directo ({label}): {slot} vuelve a responder tras {fails} fallo(s)': '[i] Live viewer ({label}): {slot} responds again after {fails} failure(s)',
    '[~] Vigilancia y grabación INICIADAS desde la app.': '[~] Watching and recording STARTED from the app.',
    '[~] Vigilancia y grabación DETENIDAS desde la app ({n} grabación(es) cortadas).': '[~] Watching and recording STOPPED from the app ({n} recording(s) cut).',
    '[~] Vigilancia y grabación INICIADAS desde el panel.': '[~] Watching and recording STARTED from the panel.',
    '[~] Vigilancia y grabación DETENIDAS desde el panel ({n} grabación(es) cortadas).': '[~] Watching and recording STOPPED from the panel ({n} recording(s) cut).',
    '[i] Eliminada sesión temporal vacía: {name}': '[i] Removed empty temp session: {name}',
    '[!] Error generando el panel:\n{detail}': '[!] Error generating the panel:\n{detail}',
    '[i] Revisión de vídeos basura: {found} de {total}.': '[i] Junk video scan: {found} of {total}.',
    '[!] Falló la revisión de vídeos basura: {exc}': '[!] Junk video scan failed: {exc}',
    '[-] Borrado desde la Biblioteca: {name}': '[-] Deleted from Library: {name}',
    '[+] Recorte guardado: {name} ({dur})': '[+] Trim saved: {name} ({dur})',
    'motivo desconocido': 'unknown reason',
    'lista de vídeo': 'video playlist',
    'lista de audio': 'audio playlist',
    'segmento': 'segment',
    'destino no permitido': 'destination not allowed',
    'respuesta vacía': 'empty response',
    'la respuesta no es una lista HLS (#EXTM3U ausente)': 'response is not an HLS playlist (missing #EXTM3U)',
    'corte a mitad ({detail})': 'cut mid-stream ({detail})',
    'la secuencia nunca llegó a estar disponible': 'the sequence never became available',
    'la lista ya no lo incluye': 'no longer listed in the playlist',
    'fragmento vacío o demasiado corto ({size} bytes)': 'empty or too-small segment ({size} bytes)',
    '[!] No se pudo preparar el estado: {exc}': '[!] Could not prepare the state: {exc}',
    'sin lista de medios válida': 'no valid media playlist',
    '[i] Ver en directo: no se pudo pedir un enlace nuevo para {user} ({exc}); se usa el de la grabación': "[i] Watch live: could not request a fresh link for {user} ({exc}); using the recording's link",
    '\n=== Motor iniciado {time} · datos: {data} · puerto {port} ===': '\n=== Engine started {time} · data: {data} · port {port} ===',
    '=== Motor detenido ===': '=== Engine stopped ===',
    '[lag] Motor bloqueado {lag} s en:\n{where}': '[lag] Engine blocked for {lag} s at:\n{where}',
    '[X] No se pudo interpretar la URL: {url}': '[X] Could not parse the URL: {url}',
    '[+] Grabando {name}...': '[+] Recording {name}...',
    '[X] Plataforma no soportada todavía: {platform}': '[X] Platform not supported yet: {platform}',
    '[i] {username} ({platform}) offline. Reintentando en {interval}s...': '[i] {username} ({platform}) offline. Retrying in {interval}s...',
    '[>] Renderizando ({n} segs): {name}': '[>] Rendering ({n} segs): {name}',
    '[i] No se descargaron segmentos reales en {name}, limpiando carpeta temporal.': '[i] No real segments were downloaded for {name}, cleaning up the temporary folder.',
    '\n[i] Proceso interrumpido por el usuario.': '\n[i] Process interrupted by the user.',
    '\n[i] Captura detenida manualmente en {name}.': '\n[i] Capture stopped manually in {name}.',
    '[!] Error durante la grabación de {name}: {exc}': '[!] Error while recording {name}: {exc}',
    'Detectado -> Plataforma: {platform} | Usuario: {user}': 'Detected -> Platform: {platform} | User: {user}',
    'Descargando segmentos de prueba en: {dir} (pulsa Ctrl+C para parar)': 'Downloading test segments to: {dir} (press Ctrl+C to stop)',
    'No hay conector para esa plataforma.': 'There is no connector for that platform.',
    'Stream URL:': 'Stream URL:',
    'No se obtuvo stream (puede estar offline, en privado o haber cambiado el endpoint).': 'No stream was obtained (it may be offline, private or the endpoint may have changed).',
    '\nPrueba detenida.': '\nTest stopped.',
    '[!] No se pudo guardar el token del motor en {path}: {exc}': '[!] Could not save the engine token to {path}: {exc}',
    '[i] Comprimiendo biblioteca con {encoder} ({codec})': '[i] Compressing library with {encoder} ({codec})',
    '[i] La GPU no pudo decodificar {name}; se comprime con el procesador': '[i] The GPU could not decode {name}; compressing with the processor',
    '[i] {encoder} no pudo comprimir {name}; se prueba {next}': '[i] {encoder} could not compress {name}; trying {next}',
    '[-] Limpieza automática ({reason}): {name}': '[-] Automatic cleanup ({reason}): {name}',
    '[!] No se pudo borrar {name}: {exc}': '[!] Could not delete {name}: {exc}',
    '[i] {label}{suffix}: corregidos {jumps} reinicio(s) de tiempo de la emisión': '[i] {label}{suffix}: fixed {jumps} stream time restart(s)',
    '[!] {label}{suffix}: hueco de tiempo de {secs}s en la pista {track} en t={at}s sin cerrar (puede verse una pausa; no se toca para no desincronizar el audio y el vídeo)': '[!] {label}{suffix}: {secs}s time gap on track {track} at t={at}s left open (a pause may be visible; left untouched to avoid desynchronizing audio and video)',
    '[!] {label}{suffix}: y {n} hueco(s) de tiempo más sin cerrar': '[!] {label}{suffix}: and {n} more unclosed time gap(s)',
    ' y {n} más': ' and {n} more',
    '[aviso] {label}{suffix}: cerrado(s) {n} hueco(s) de tiempo en pista(s) {tracks} ({detail}{more}) para evitar que el vídeo se congele': '[warn] {label}{suffix}: closed {n} time gap(s) on track(s) {tracks} ({detail}{more}) to prevent the video from freezing',
    '[i] Eliminada carpeta temporal ya renderizada: {name}': '[i] Removed already-rendered temporary folder: {name}',
    '[!] {name}: los tramos no se pudieron unir tras varios intentos; se descarta el temporal': '[!] {name}: parts could not be merged after several attempts; discarding temporary files',
    '[!] No se pudo guardar el índice de {name}: {exc}': '[!] Could not save the index for {name}: {exc}',
    '[i] La GPU no pudo decodificar este vídeo ({err}); se recodifica con el procesador': '[i] The GPU could not decode this video ({err}); re-encoding with the processor',
    '[i] {name}: cambia de resolución ({sizes}); se guarda en {n} vídeos': '[i] {name}: resolution changes ({sizes}); saving into {n} videos',
    '[!] ffmpeg (copia) falló o no cortó donde debía: {err}': '[!] ffmpeg (copy) failed or did not cut where it should: {err}',
    '[✓] Completado con éxito (sin recodificar): {name}': '[✓] Completed successfully (without re-encoding): {name}',
    '[i] Ya existe en destino, omitiendo y limpiando temporal: {name}': '[i] Already exists at destination, skipping and cleaning up temporary files: {name}',
    '[!] Sin fragmentos reales de video en: {name}': '[!] No real video fragments in: {name}',
    '[i] {name}: emisión cifrada (SAMPLE-AES), se descifra al unir': '[i] {name}: encrypted stream (SAMPLE-AES), decrypted when merging',
    '[>] Uniendo sin recodificar: {name}': '[>] Merging without re-encoding: {name}',
    ' con marca de agua': ' with watermark',
    '[>] Renderizando{watermark} ({codec}): {name}': '[>] Rendering{watermark} ({codec}): {name}',
    '[X] Error FFmpeg en {name}: {err}': '[X] FFmpeg error in {name}: {err}',
    '[i] Borrado intermedio de un render interrumpido: {name}': '[i] Removed intermediate file from an interrupted render: {name}',
    '[!] No se pudo unir sin recodificar {name}: se recodifica': '[!] Could not merge without re-encoding {name}: re-encoding',
    '[i] {name}: marca de agua en el vídeo final ({w}x{h})': '[i] {name}: watermark on the final video ({w}x{h})',
    '[!] {name}: fallo al recodificar con {encoder}: {err}': '[!] {name}: failed to re-encode with {encoder}: {err}',
    '[!] {name}: no se pudo aplicar la marca de agua; se une sin ella': '[!] {name}: could not apply the watermark; merging without it',
    '[✓] Completado con éxito: {name}': '[✓] Completed successfully: {name}',
    '[!] ffmpeg dejó de leer la entrada: {exc}': '[!] ffmpeg stopped reading input: {exc}',
    '[i] {name}: tramo {i} solo de audio; se salta': '[i] {name}: part {i} is audio-only; skipping',
    '[!] {name}: el audio separado no se pudo leer, se usa el del vídeo': "[!] {name}: separate audio could not be read, using the video's audio",
    '[!] {name}: la vía rápida falló, se une de la forma normal': '[!] {name}: fast path failed, merging the usual way',
    '[✓] Completado con éxito: {name} ({encoder})': '[✓] Completed successfully: {name} ({encoder})',
    ' · {n} trozos unidos': ' · {n} parts merged',
    '[+] Unidos {n} trozos -> {name} ({dur})': '[+] Merged {n} parts -> {name} ({dur})',
    '[-] Descartado por corto ({total} < {min}): {name}{moved}': '[-] Discarded as too short ({total} < {min}): {name}{moved}',
    '[!] Acción al terminar: {exc}': '[!] Post-action: {exc}',
    '[!] Error al cerrar {name}: {exc}': '[!] Error closing {name}: {exc}',
    '[i] Unión de {name} interrumpida al cerrar; se repetirá al abrir.': '[i] Merge of {name} interrupted on shutdown; it will be retried on next start.',
    '[!] No se pudieron unir {n} trozos de {name}; se dejan separados.': '[!] Could not merge {n} parts of {name}; leaving them separate.',
    '[!] No se pudo apartar el descartado {name}: {exc}': '[!] Could not move the discarded video {name}: {exc}',
    '{name} ({total} < {min}).': '{name} ({total} < {min}).',
    '[i] Acción al terminar lanzada para {name}': '[i] Post-action launched for {name}',
    '[!] Acción al terminar: no se pudo ejecutar «{command}» ({exc})': '[!] Post-action: could not run «{command}» ({exc})',
    '[i] {title}: {message}': '[i] {title}: {message}',
    '[!] No se pudo mostrar el aviso: {exc}': '[!] Could not show the notification: {exc}',
    '[!] Webhook: no se pudo enviar a {url}: {exc}': '[!] Webhook: could not send to {url}: {exc}',
    '[!] Webhook: HTTP {status} de {url}': '[!] Webhook: HTTP {status} from {url}',
    '[i] {user}: sin datos tras varios intentos; se cierra la grabación': '[i] {user}: no data after several attempts; closing the recording',
    '[i] {user}: la emisión manda solo audio; se descarta hasta que vuelva el vídeo': '[i] {user}: stream is audio-only; discarding until video returns',
    '[i] {user}: AmateurTV no ofrece la emisión ahora mismo ({text}); se reintenta': '[i] {user}: AmateurTV is not offering the stream right now ({text}); retrying',
    '[!] {user}: conexión de AmateurTV interrumpida ({text}); se reintenta': '[!] {user}: AmateurTV connection interrupted ({text}); retrying',
    '[!] {name}: error de red al pedir medios ({kind}: {detail})': '[!] {name}: network error requesting media ({kind}: {detail})',
    '[!] Respuesta no válida como HLS (#EXTM3U ausente): {url}': '[!] Invalid HLS response (#EXTM3U missing): {url}',
    '[!] {session}: hueco de continuidad en {track}: falta el segmento {seq}{dur} ({why})': '[!] {session}: continuity gap on {track}: missing segment {seq}{dur} ({why})',
    '[i] {session} ({track}): {real} segmento(s) descargado(s), {recovered} recuperado(s) tras fallo, {missing} perdido(s)': '[i] {session} ({track}): {real} segment(s) downloaded, {recovered} recovered after failure, {missing} lost',
    '[!] {session}: no se pudo leer la lista de emisión; se reintentará más tarde': '[!] {session}: could not read the stream playlist; it will be retried later',
    '[i] {session}: calidad elegida {quality} (de {n} variantes)': '[i] {session}: quality selected {quality} (out of {n} variants)',
    '[i] {session}: la lista de {track} vuelve a responder': '[i] {session}: the {track} playlist responds again',
    '[!] {session}: no se pudo descargar el segmento de inicio de {track} ({reason}): el vídeo no se podrá unir': '[!] {session}: could not download the {track} init segment ({reason}): the video cannot be merged',
    '[!] Error HTTP {status} al solicitar master playlist: {url}': '[!] HTTP error {status} requesting master playlist: {url}',
    '[!] Excepción de red al resolver master playlist: {exc}': '[!] Network exception resolving master playlist: {exc}',
    'sin respuesta (red o tiempo de espera)': 'no response (network or timeout)',
    '[aviso] {session}: la lista de {track} devolvió {why}; se reintenta': '[warn] {session}: the {track} playlist returned {why}; retrying',
    '[!] La lista de {track} responde HTTP {status}: se deja de intentar ({url})': '[!] The {track} playlist returns HTTP {status}: giving up ({url})',
    '[i] {session}: cambia la dirección del segmento de inicio de {track}; se reintenta con la nueva': '[i] {session}: the {track} init segment URL changed; retrying with the new one',
    '[aviso] {session}: la lista de {track} retrocede a la secuencia {seq} (posible reinicio de la emisión); se continúa la numeración': '[warn] {session}: the {track} playlist goes back to sequence {seq} (possible stream restart); continuing numbering',
    '[!] {session}: esa variante no dio segmentos; se prueba {quality}': '[!] {session}: that variant gave no segments; trying {quality}',
    '[i] {session}: segmento de {track} {seq} recuperado tras {attempts} intento(s)': '[i] {session}: {track} segment {seq} recovered after {attempts} attempt(s)',
    '[aviso] {session}: fallo al bajar el segmento de {track} {seq} ({reason}); se reintenta mientras siga en la lista': '[warn] {session}: failed to download {track} segment {seq} ({reason}); retrying while it remains in the playlist',
    '[i] {session}: segmento de inicio de {track} descargado': '[i] {session}: {track} init segment downloaded',
    '[aviso] {session}: fallo al bajar el inicio de {track} ({reason}); se reintenta': '[warn] {session}: failed to download the {track} init segment ({reason}); retrying',
    '[!] {session}: la lista anuncia {ew}x{eh} pero la emisión real es {rw}x{rh}: se graba la calidad real': '[!] {session}: playlist announces {ew}x{eh} but the actual stream is {rw}x{rh}: recording the real quality',
    'vídeo': 'video',
    'medios': 'media',
    'no disponible': 'not available',
    'sin respuesta': 'no response',
    'no se llegó a intentar': 'not attempted',
    'sin descargar al cerrar la sesión: {why}': 'not downloaded when the session closed: {why}',
    'fragmento MPEG-TS demasiado corto': 'MPEG-TS fragment too short',
    'no parece un fragmento MPEG-TS válido o está incompleto': 'does not look like a valid MPEG-TS fragment or is incomplete',
    'fragmento fMP4 demasiado corto': 'fMP4 fragment too short',
    'fragmento fMP4 truncado en la cabecera de una caja': 'fMP4 fragment truncated in a box header',
    'fragmento fMP4 truncado (caja {name})': 'fMP4 fragment truncated (box {name})',
    'fragmento fMP4 truncado (bytes sueltos al final)': 'fMP4 fragment truncated (trailing bytes)',
    'no parece un fragmento fMP4 válido': 'does not look like a valid fMP4 fragment',
    'tipo de contenido no multimedia ({content_type})': 'non-media content type ({content_type})',
    'fragmento vacío o demasiado corto ({n} bytes)': 'empty or too-short fragment ({n} bytes)',
    'la respuesta es HTML, no vídeo': 'the response is HTML, not video',
    'la respuesta es una lista HLS, no un fragmento': 'the response is an HLS playlist, not a fragment',
    '[i] {session} ({track}): {hidden} aviso(s) de hueco de continuidad resumidos en el total de {missing} perdido(s)': '[i] {session} ({track}): {hidden} continuity gap notice(s) summarized in the total of {missing} lost',
    '[i] {session} ({track}): {hidden} aviso(s) repetidos de descarga se resumen en el total': '[i] {session} ({track}): {hidden} repeated download notice(s) summarized in the total',
}

_PLACEHOLDER = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?::[^}]*)?\}")
_PATTERNS: list[tuple[re.Pattern, str, list[str]]] | None = None


class _Keep(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _format(template: str, values: dict) -> str:
    if not values:
        return template
    try:
        return template.format_map(_Keep(values))
    except (ValueError, IndexError, KeyError):
        return template


def _fill(template: str, values: dict) -> str:
    """Sustituye {nombre} (con o sin formato) por el texto ya formateado."""
    return _PLACEHOLDER.sub(lambda m: str(values.get(m.group(1), m.group(0))), template)


def _patterns() -> list[tuple[re.Pattern, str, list[str]]]:
    global _PATTERNS
    if _PATTERNS is not None:
        return _PATTERNS
    compiled: list[tuple[re.Pattern, str, list[str]]] = []
    for source, target in EN.items():
        if "{" not in source:
            continue
        names: list[str] = []
        out: list[str] = []
        pos = 0
        found = list(_PLACEHOLDER.finditer(source))
        for idx, m in enumerate(found):
            out.append(re.escape(source[pos:m.start()]))
            # El último marcador puede quedar vacío ("...pausado.{tail}").
            out.append(f"(?P<g{idx}>.*)" if idx == len(found) - 1 else f"(?P<g{idx}>.+?)")
            names.append(m.group(1))
            pos = m.end()
        out.append(re.escape(source[pos:]))
        try:
            rx = re.compile("".join(out), re.S)
        except re.error:
            continue
        compiled.append((rx, target, names))
    # Las plantillas más largas primero: "Añadido {n} a «x»" antes que "Añadido {n}".
    compiled.sort(key=lambda item: len(item[0].pattern), reverse=True)
    _PATTERNS = compiled
    return compiled


_DISK_WARNING = re.compile(r"^Grabación pausada por poco espacio \(mínimo ([\d.,]+) GB\): (.*)$", re.S)
_DISK_ITEM = re.compile(r"^(.+?) \((grabaciones|temporales)\): ([\d.,]+) GB libres$")


def _disk_warning_en(text: str) -> str | None:
    """Aviso de disco compuesto: «... : Disco (grabaciones): 3.2 GB libres; ...»."""
    m = _DISK_WARNING.match(text)
    if m is None:
        return None
    parts = []
    for item in m.group(2).split("; "):
        mi = _DISK_ITEM.match(item)
        if mi is None:
            parts.append(item)
            continue
        label = "recordings" if mi.group(2) == "grabaciones" else "temporary"
        parts.append(f"{mi.group(1)} ({label}): {mi.group(3)} GB free")
    return f"Recording paused because of low disk space (minimum {m.group(1)} GB): " + "; ".join(parts)


def tr(text: object, **values) -> str:
    """Traduce al idioma en curso. Sin traducción conocida, deja el texto tal cual."""
    source = str(text)
    if not source:
        return source
    lang = get_language()
    if lang == "es":
        return _format(source, values)
    disk = _disk_warning_en(source)
    if disk is not None:
        return disk
    target = EN.get(source)
    if target is not None and ("{" not in source or values):
        return _format(target, values)
    for rx, target, names in _patterns():
        m = rx.fullmatch(source)
        if m is not None:
            captured = {name: m.group(f"g{i}") for i, name in enumerate(names)}
            return _fill(target, captured)
    return _format(source, values)


# ------------------------------------------------------- traducción de HTML
# Para el panel web antiguo: en vez de envolver cada etiqueta del HTML en tr(),
# se traduce el HTML ya generado (nodos de texto y atributos visibles). Lo que no
# esté en el catálogo se queda igual.
_TRANSLATABLE_ATTRS = {"title", "placeholder", "aria-label", "alt"}
_JS_LITERAL = re.compile(r"""(?P<q>['"`])(?P<body>(?:\\.|(?!\1).)*)\1""")


def tr_js(source: str) -> str:
    """Traduce literales de texto de un <script> (solo frases del catálogo)."""
    if get_language() == "es":
        return source

    def one(m: re.Match) -> str:
        body = m.group("body")
        if len(body) < 6 or " " not in body or "${" in body:
            return m.group(0)
        if not body[:1].isupper() and body[:1] not in "¿<[":
            return m.group(0)
        target = EN.get(body)
        if target is None:
            return m.group(0)
        quote = m.group("q")
        target = target.replace("\\", "\\\\")
        if quote == "`":
            target = target.replace("`", "\\`").replace("${", "\\${")
        else:
            target = target.replace(quote, "\\" + quote)
        return quote + target + quote

    out = _JS_LITERAL.sub(one, source)
    # Cadenas con partes variables o anidadas: se cambian tal cual, sin tocar el código.
    for spanish, english in (
        ('¿Borrar definitivamente "${it.name}"?', 'Delete "${it.name}" permanently?'),
        ('¿Borrar definitivamente "${b.dataset.name}"?', 'Delete "${b.dataset.name}" permanently?'),
        ("'Sin vista previa'", "'No preview'"),
        ('<b>Se borrarían ${lastPreview.count} vídeo(s) (${lastPreview.gb} GB)</b><br>',
         '<b>${lastPreview.count} video(s) (${lastPreview.gb} GB) would be deleted</b><br>'),
        ('La limpieza automática borrará ${lastPreview.count} vídeo(s) (${lastPreview.gb} GB) de forma permanente. ¿Guardar?',
         'Automatic cleanup will permanently delete ${lastPreview.count} video(s) (${lastPreview.gb} GB). Save?'),
        ('· ${d.total} vídeos · ${d.total_size}', '· ${d.total} videos · ${d.total_size}'),
    ):
        out = out.replace(spanish, english)
    return out


class _HtmlTranslator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.raw = 0  # dentro de <script>/<style>: solo se traducen los textos del script
        self.script = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.raw += 1
        if tag == "script":
            self.script += 1
        self.out.append(self._tag(tag, attrs, False))

    def handle_startendtag(self, tag, attrs):
        self.out.append(self._tag(tag, attrs, True))

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.raw:
            self.raw -= 1
        if tag == "script" and self.script:
            self.script -= 1
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.raw and data.strip():
            lead = data[: len(data) - len(data.lstrip())]
            tail = data[len(data.rstrip()):]
            data = lead + tr(data.strip()) + tail
        elif self.script:
            data = tr_js(data)
        self.out.append(data)

    def handle_entityref(self, name):
        self.out.append(f"&{name};")

    def handle_charref(self, name):
        self.out.append(f"&#{name};")

    def handle_comment(self, data):
        self.out.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.out.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.out.append(f"<![{data}]>")

    def _tag(self, tag, attrs, closed):
        parts = [tag]
        for key, value in attrs:
            if value is None:
                parts.append(key)
                continue
            if key in _TRANSLATABLE_ATTRS:
                value = tr(value)
            parts.append(f'{key}="{_html.escape(value, quote=True)}"')
        return "<" + " ".join(parts) + (" />" if closed else ">")


def tr_html(source: str) -> str:
    """Traduce un HTML al idioma en curso (texto y atributos visibles)."""
    if get_language() == "es" or not source:
        return source
    parser = _HtmlTranslator()
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        return source
    return "".join(parser.out)
