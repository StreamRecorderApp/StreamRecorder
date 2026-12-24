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
    'Iniciar vigilancia y grabación': 'Start watching and recording',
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
