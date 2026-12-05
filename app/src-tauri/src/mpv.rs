//! Reproductor mpv integrado dentro de la ventana de la app.
//!
//! Se crea una ventana hija (nativa) encima de la zona del reproductor y mpv dibuja dentro
//! (`--wid`). La interfaz web le dice dónde ponerla y la app lo controla por su tubería JSON
//! (`--input-ipc-server`). Lo que pasa en mpv (posición, pausa, pantalla completa, teclas)
//! llega a la interfaz como eventos "mpv".
//!
//! Usa solo el mpv que va dentro del programa (recursos/mpv), con su configuración y la skin
//! suji: no depende de que el equipo tenga mpv instalado.

#[cfg(windows)]
use std::fs::File;
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::atomic::{AtomicIsize, AtomicU64, Ordering};
use std::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, Manager};

#[derive(Deserialize, Clone, Copy, Debug)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
}

/// Conexión con la tubería de órdenes de mpv: named pipe en Windows, socket Unix en el resto.
#[cfg(windows)]
pub(crate) type Pipe = File;
#[cfg(not(windows))]
pub(crate) type Pipe = std::os::unix::net::UnixStream;

struct Running {
    child: Child,
    writer: Pipe,
    reader: BufReader<Pipe>,
}

/// Regla para no bloquear la app: el hilo de la interfaz nunca toma `inner` (solo lee `host`,
/// que es atómico), y quien tiene `inner` puede esperar al hilo de la interfaz sin riesgo.
#[derive(Default)]
pub struct MpvState {
    inner: Mutex<Option<Running>>,
    host: AtomicIsize, // ventana hija donde dibuja mpv (0 = ninguna)
    next_id: AtomicU64,
}

#[cfg(windows)]
const MPV_EXE: &str = "mpv.exe";
#[cfg(not(windows))]
const MPV_EXE: &str = "mpv";

pub(crate) fn mpv_dir(app: &AppHandle) -> Option<PathBuf> {
    let dir = app.path().resource_dir().ok()?.join("mpv");
    let dir = PathBuf::from(dir.to_string_lossy().trim_start_matches(r"\\?\").to_string());
    dir.join(MPV_EXE).exists().then_some(dir)
}

pub(crate) fn mpv_exe(dir: &Path) -> PathBuf {
    dir.join(MPV_EXE)
}

/// Nombre único de la tubería/socket de control de mpv.
pub(crate) fn pipe_name(tag: &str) -> String {
    #[cfg(windows)]
    {
        format!(r"\\.\pipe\streamrecorder-{tag}")
    }
    #[cfg(not(windows))]
    {
        std::env::temp_dir()
            .join(format!("streamrecorder-{tag}.sock"))
            .to_string_lossy()
            .into_owned()
    }
}

pub(crate) fn connect_pipe(name: &str, deadline: Instant) -> Result<Pipe, String> {
    loop {
        #[cfg(windows)]
        let attempt = std::fs::OpenOptions::new().read(true).write(true).open(name);
        #[cfg(not(windows))]
        let attempt = std::os::unix::net::UnixStream::connect(name);
        match attempt {
            Ok(pipe) => return Ok(pipe),
            Err(e) if Instant::now() > deadline => return Err(format!("mpv no respondió: {e}")),
            Err(_) => std::thread::sleep(Duration::from_millis(50)),
        }
    }
}

/// Ventana nativa donde se dibuja mpv. En Windows es una ventana hija de la app; en macOS
/// mpv abre su propia ventana (no admite incrustarse), así que no hay ventana anfitriona.
pub(crate) fn main_window_handle(app: &AppHandle) -> Result<isize, String> {
    #[cfg(windows)]
    {
        Ok(app
            .get_webview_window("main")
            .ok_or("No hay ventana principal.")?
            .hwnd()
            .map_err(|e| e.to_string())?
            .0 as isize)
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        Ok(0)
    }
}

// ---------------------------------------------------------------- ventana hija (Win32)
#[cfg(windows)]
pub(crate) mod win {
    use windows_sys::Win32::Foundation::HWND;
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        CreateWindowExW, DestroyWindow, SetWindowPos, ShowWindow, HWND_TOP, SWP_NOACTIVATE, SWP_SHOWWINDOW,
        SW_HIDE, WS_CHILD, WS_CLIPCHILDREN, WS_CLIPSIBLINGS,
    };

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(std::iter::once(0)).collect()
    }

    /// Clase propia para la zona del vídeo. No sirve "STATIC": deja pasar el ratón a lo que hay
    /// debajo (responde HTTRANSPARENT), así que mpv y suji no recibían movimientos ni clics.
    fn host_class() -> Vec<u16> {
        use std::sync::Once;
        use windows_sys::Win32::Graphics::Gdi::{GetStockObject, BLACK_BRUSH};
        use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
        use windows_sys::Win32::UI::WindowsAndMessaging::{DefWindowProcW, RegisterClassExW, WNDCLASSEXW};
        static REGISTER: Once = Once::new();
        let name = wide("StreamRecorderMpvHost");
        REGISTER.call_once(|| unsafe {
            let wc = WNDCLASSEXW {
                cbSize: std::mem::size_of::<WNDCLASSEXW>() as u32,
                style: 0,
                lpfnWndProc: Some(DefWindowProcW),
                cbClsExtra: 0,
                cbWndExtra: 0,
                hInstance: GetModuleHandleW(std::ptr::null()),
                hIcon: std::ptr::null_mut(),
                hCursor: std::ptr::null_mut(),
                hbrBackground: GetStockObject(BLACK_BRUSH) as _,
                lpszMenuName: std::ptr::null(),
                lpszClassName: name.as_ptr(),
                hIconSm: std::ptr::null_mut(),
            };
            RegisterClassExW(&wc);
        });
        name
    }

    pub fn create_host(parent: isize) -> isize {
        use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
        let class = host_class();
        let title = wide("");
        unsafe {
            CreateWindowExW(
                0,
                class.as_ptr(),
                title.as_ptr(),
                WS_CHILD | WS_CLIPSIBLINGS | WS_CLIPCHILDREN,
                0,
                0,
                1,
                1,
                parent as HWND,
                std::ptr::null_mut(),
                GetModuleHandleW(std::ptr::null()),
                std::ptr::null(),
            ) as isize
        }
    }

    pub fn place(host: isize, x: i32, y: i32, w: i32, h: i32) {
        unsafe {
            if w <= 0 || h <= 0 {
                ShowWindow(host as HWND, SW_HIDE);
            } else {
                SetWindowPos(host as HWND, HWND_TOP, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW);
            }
        }
    }

    pub fn hide(host: isize) {
        unsafe {
            ShowWindow(host as HWND, SW_HIDE);
        }
    }

    /// mpv incrustado (--wid) deja su ventana desactivada, y Windows no manda el ratón a una ventana
    /// desactivada: le llegaba a la zona de debajo y suji nunca se enteraba. Se reactiva aquí.
    /// Devuelve true si encontró la ventana de mpv.
    pub fn enable_mpv_window(host: isize) -> bool {
        use windows_sys::Win32::Foundation::{BOOL, LPARAM};
        use windows_sys::Win32::UI::Input::KeyboardAndMouse::{EnableWindow, IsWindowEnabled};
        use windows_sys::Win32::UI::WindowsAndMessaging::EnumChildWindows;
        unsafe extern "system" fn each(h: HWND, found: LPARAM) -> BOOL {
            unsafe {
                if IsWindowEnabled(h) == 0 {
                    EnableWindow(h, 1);
                }
                *(found as *mut bool) = true;
            }
            1
        }
        let mut found = false;
        unsafe {
            EnumChildWindows(host as HWND, Some(each), &mut found as *mut bool as LPARAM);
        }
        found
    }

    pub fn destroy(host: isize) {
        unsafe {
            DestroyWindow(host as HWND);
        }
    }
}

/// En macOS/Linux no hay ventana hija: mpv abre la suya. Estas funciones existen para que el
/// resto del código sea el mismo en todas las plataformas.
#[cfg(not(windows))]
pub(crate) mod win {
    pub fn create_host(_parent: isize) -> isize {
        1 // identificador ficticio: no hay ventana anfitriona
    }

    pub fn place(_host: isize, _x: i32, _y: i32, _w: i32, _h: i32) {}

    pub fn hide(_host: isize) {}

    #[allow(dead_code)]
    pub fn enable_mpv_window(_host: isize) -> bool {
        false
    }

    pub fn destroy(_host: isize) {}
}

/// mpv (y el mpv de las miniaturas) se cierran solos si la app desaparece, aunque sea de golpe:
/// van dentro de un "trabajo" de Windows que se cierra con la app.
#[cfg(windows)]
pub(crate) fn tie_to_app(child: &Child) {
    use std::os::windows::io::AsRawHandle;
    use std::sync::OnceLock;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation, SetInformationJobObject,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    };
    static JOB: OnceLock<isize> = OnceLock::new();
    let job = *JOB.get_or_init(|| unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() {
            return 0;
        }
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            &info as *const _ as *const _,
            std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
        );
        job as isize
    });
    if job != 0 {
        unsafe {
            AssignProcessToJobObject(job as _, child.as_raw_handle() as _);
        }
    }
}

/// Ejecuta `f` en el hilo de la interfaz (las ventanas Win32 son de ese hilo) y espera el resultado.
pub(crate) fn on_main<T: Send + 'static>(app: &AppHandle, f: impl FnOnce() -> T + Send + 'static) -> Option<T> {
    let (tx, rx) = mpsc::channel();
    app.run_on_main_thread(move || {
        let _ = tx.send(f());
    })
    .ok()?;
    rx.recv_timeout(Duration::from_secs(5)).ok()
}

pub(crate) fn kill_tree(pid: u32) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        let _ = Command::new("taskkill")
            .args(["/PID", &pid.to_string(), "/T", "/F"])
            .creation_flags(0x0800_0000)
            .status();
    }
    #[cfg(not(windows))]
    {
        let _ = Command::new("pkill").args(["-P", &pid.to_string()]).status();
    }
}

impl MpvState {
    fn ensure_started(&self, app: &AppHandle) -> Result<(), String> {
        let mut guard = self.inner.lock().unwrap();
        if let Some(r) = guard.as_mut() {
            if r.child.try_wait().ok().flatten().is_none() {
                return Ok(());
            }
            // mpv se cerró: se limpia y se arranca otro
            let host = self.host.swap(0, Ordering::SeqCst);
            if host != 0 {
                let _ = on_main(app, move || win::destroy(host));
            }
            *guard = None;
        }
        let dir = mpv_dir(app).ok_or("El reproductor mpv no está en el programa.")?;
        let exe = mpv_exe(&dir);
        let parent = main_window_handle(app)?;
        let host = on_main(app, move || win::create_host(parent)).ok_or("No se pudo crear la zona del vídeo.")?;
        if host == 0 {
            return Err("No se pudo crear la zona del vídeo.".into());
        }

        let mut cmd = Command::new(&exe);
        #[cfg(windows)]
        cmd.arg(format!("--wid={host}"));
        cmd.args([
            format!("--input-ipc-server={}", pipe_name(&format!("mpv-{}", std::process::id()))),
            format!("--config-dir={}", dir.join("portable_config").display()),
            format!("--script-opts-append=thumbfast-mpv_path={}", exe.display()),
            "--idle=yes".into(),
            "--force-window=yes".into(),
        ]);
        // Registro de mpv para diagnosticar (solo si se pide): SR_MPV_LOG=ruta\mpv.log
        if let Ok(log) = std::env::var("SR_MPV_LOG") {
            cmd.arg(format!("--log-file={log}"));
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000); // sin consola
        }
        let child = cmd.spawn().map_err(|e| format!("No se pudo abrir mpv: {e}"))?;
        #[cfg(windows)]
        tie_to_app(&child);

        // Conexión de órdenes (sin eventos) y conexión de eventos (hilo aparte)
        let deadline = Instant::now() + Duration::from_secs(8);
        let pipe = pipe_name(&format!("mpv-{}", std::process::id()));
        let cmd_pipe = connect_pipe(&pipe, deadline)?;
        let ev_pipe = connect_pipe(&pipe, deadline)?;
        let mut writer = cmd_pipe.try_clone().map_err(|e| e.to_string())?;
        let reader = BufReader::new(cmd_pipe);
        writer
            .write_all(b"{\"command\":[\"disable_event\",\"all\"]}\n")
            .map_err(|e| e.to_string())?;

        let app2 = app.clone();
        std::thread::spawn(move || events_loop(app2, ev_pipe));

        // Vigilante: mientras viva este mpv, su ventana se mantiene activa (para que reciba el ratón).
        // Solo hace falta cuando mpv va incrustado (Windows).
        #[cfg(windows)]
        {
            let app3 = app.clone();
            std::thread::spawn(move || {
                loop {
                    std::thread::sleep(Duration::from_millis(300));
                    let state = app3.state::<MpvState>();
                    if state.host.load(Ordering::SeqCst) != host {
                        break; // mpv cerrado o sustituido
                    }
                    win::enable_mpv_window(host);
                }
            });
        }

        self.host.store(host, Ordering::SeqCst);
        *guard = Some(Running { child, writer, reader });
        Ok(())
    }

    fn command(&self, args: Value) -> Result<Value, String> {
        let mut guard = self.inner.lock().unwrap();
        let r = guard.as_mut().ok_or("mpv no está abierto.")?;
        let id = self.next_id.fetch_add(1, Ordering::SeqCst) + 1;
        let line = json!({ "command": args, "request_id": id }).to_string() + "\n";
        r.writer.write_all(line.as_bytes()).map_err(|e| e.to_string())?;
        let deadline = Instant::now() + Duration::from_secs(10);
        let mut buf = String::new();
        loop {
            buf.clear();
            if r.reader.read_line(&mut buf).map_err(|e| e.to_string())? == 0 {
                return Err("mpv se cerró.".into());
            }
            if let Ok(v) = serde_json::from_str::<Value>(&buf) {
                if v.get("request_id").and_then(Value::as_u64) == Some(id) {
                    return match v.get("error").and_then(Value::as_str) {
                        Some("success") | None => Ok(v.get("data").cloned().unwrap_or(Value::Null)),
                        Some(e) => Err(format!("mpv: {e}")),
                    };
                }
            }
            if Instant::now() > deadline {
                return Err("mpv tardó demasiado en responder.".into());
            }
        }
    }

    fn host(&self) -> Option<isize> {
        match self.host.load(Ordering::SeqCst) {
            0 => None,
            h => Some(h),
        }
    }

    pub fn shutdown(&self, app: &AppHandle) {
        if let Some(mut r) = self.inner.lock().unwrap().take() {
            kill_tree(r.child.id()); // también el mpv de las miniaturas (thumbfast)
            let _ = r.child.kill();
        }
        let host = self.host.swap(0, Ordering::SeqCst);
        if host != 0 {
            let _ = on_main(app, move || win::destroy(host));
        }
    }
}

fn events_loop(app: AppHandle, pipe: Pipe) {
    let mut writer = match pipe.try_clone() {
        Ok(w) => w,
        Err(_) => return,
    };
    let props = ["time-pos", "pause", "duration", "fullscreen", "eof-reached", "volume", "mute", "speed", "path"];
    for (i, p) in props.iter().enumerate() {
        let line = json!({ "command": ["observe_property", i + 1, p] }).to_string() + "\n";
        if writer.write_all(line.as_bytes()).is_err() {
            return;
        }
    }
    let mut reader = BufReader::new(pipe);
    let mut buf = String::new();
    loop {
        buf.clear();
        match reader.read_line(&mut buf) {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                if let Ok(v) = serde_json::from_str::<Value>(&buf) {
                    if v.get("event").is_some() {
                        let _ = app.emit("mpv", v);
                    }
                }
            }
        }
    }
    let _ = app.emit("mpv", json!({ "event": "closed" }));
}

// ---------------------------------------------------------------- órdenes para la interfaz

#[tauri::command]
pub fn mpv_available(app: AppHandle) -> bool {
    mpv_dir(&app).is_some()
}

/// Abre un vídeo en la zona `rect` (píxeles físicos, relativos a la ventana) desde `start` segundos.
#[tauri::command]
pub async fn mpv_open(
    app: AppHandle,
    path: String,
    start: f64,
    rect: Rect,
    volume: Option<f64>,
    user_agent: Option<String>,
    referrer: Option<String>,
) -> Result<(), String> {
    let state = app.state::<MpvState>();
    state.ensure_started(&app)?;
    let host = state.host().ok_or("mpv no está abierto.")?;
    let _ = on_main(&app, move || win::place(host, rect.x, rect.y, rect.w, rect.h));
    if let Some(v) = volume {
        let _ = state.command(json!(["set_property", "volume", v]));
    }
    // Opciones solo para este vídeo. Los valores van como %longitud%texto para que las comas o
    // los signos que lleven no se confundan con el separador de opciones.
    let quote = |v: &str| format!("%{}%{}", v.len(), v);
    let mut opts: Vec<String> = Vec::new();
    if start > 0.0 {
        opts.push(format!("start={start:.3}"));
    }
    if let Some(ua) = user_agent.filter(|v| !v.is_empty()) {
        opts.push(format!("user-agent={}", quote(&ua)));
    }
    if let Some(r) = referrer.filter(|v| !v.is_empty()) {
        opts.push(format!("referrer={}", quote(&r)));
    }
    state.command(json!(["loadfile", path, "replace", -1, opts.join(",")]))?;
    let _ = state.command(json!(["set_property", "pause", false]));

    // La primera vez que mpv abre el audio, Windows avisa de un "cambio de dispositivo" y mpv puede
    // quedarse esperando sin empezar. Si al rato no avanza (y no está en pausa) se le da un empujón:
    // un salto al punto donde está, que lo pone en marcha.
    let app2 = app.clone();
    std::thread::spawn(move || {
        let state = app2.state::<MpvState>();
        let get = |p: &str| state.command(json!(["get_property", p])).ok();
        let mut last = None;
        for wait in [1200u64, 2000, 3000] {
            std::thread::sleep(Duration::from_millis(wait));
            let paused = get("pause").and_then(|v| v.as_bool()).unwrap_or(true);
            let idle = get("idle-active").and_then(|v| v.as_bool()).unwrap_or(true);
            let pos = get("time-pos").and_then(|v| v.as_f64());
            if paused || idle {
                return;
            }
            if pos.is_some() && pos != last && last.is_some() {
                return; // avanza: todo bien
            }
            let stuck = get("seeking").and_then(|v| v.as_bool()).unwrap_or(false)
                || (last.is_some() && pos == last);
            if stuck {
                let _ = state.command(json!(["seek", pos.unwrap_or(0.0), "absolute+exact"]));
            }
            last = pos.or(Some(0.0));
        }
    });
    Ok(())
}

#[tauri::command]
pub fn mpv_rect(app: AppHandle, rect: Rect) {
    if let Some(host) = app.state::<MpvState>().host() {
        let _ = app.run_on_main_thread(move || win::place(host, rect.x, rect.y, rect.w, rect.h));
    }
}

#[tauri::command]
pub async fn mpv_command(app: AppHandle, args: Value) -> Result<Value, String> {
    app.state::<MpvState>().command(args)
}

/// Para el vídeo y esconde la zona (mpv se queda abierto, en espera, para abrir el siguiente al momento).
#[tauri::command]
pub async fn mpv_stop(app: AppHandle) -> Result<(), String> {
    let state = app.state::<MpvState>();
    if let Some(host) = state.host() {
        let _ = on_main(&app, move || win::hide(host));
        let _ = state.command(json!(["stop"]));
    }
    Ok(())
}
