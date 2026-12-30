//! StreamRecorder — app de escritorio (Tauri).
//!
//! La ventana muestra la interfaz (Svelte). La grabación, el render y las plataformas los hace el
//! motor (por ahora en Python), que esta app arranca como proceso acompañante y cierra de forma
//! ordenada al salir. Se comunican por HTTP en 127.0.0.1.

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, WindowEvent};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;

const DEFAULT_ENGINE_PORT: u16 = 8085;

/// Puerto del motor (STREAMRECORDER_PORT permite otro en desarrollo).
fn engine_port() -> u16 {
    std::env::var("STREAMRECORDER_PORT").ok().and_then(|p| p.parse().ok()).unwrap_or(DEFAULT_ENGINE_PORT)
}
const ENGINE_SIDECAR: &str = "StreamRecorderEngine";

#[derive(Default)]
struct AppState {
    child: Mutex<Option<CommandChild>>,
    engine_running: AtomicBool,
    engine_error: Mutex<Option<String>>,
    data_dir: Mutex<PathBuf>,
    close_to_tray: AtomicBool,
    quitting: AtomicBool,
    restarting: AtomicBool,
    /// Identifica cada arranque del motor para ignorar eventos del proceso anterior.
    engine_generation: AtomicU64,
}

#[derive(Serialize)]
struct EngineInfo {
    base_url: String,
    data_dir: String,
    token: String,
    error: Option<String>,
}

// ------------------------------------------------------------------ HTTP mínimo al motor

/// Petición HTTP muy simple a 127.0.0.1 (solo para ping/apagado; la interfaz usa fetch).
fn engine_http(method: &str, path: &str, token: Option<&str>, timeout: Duration) -> Option<String> {
    let addr = SocketAddr::from(([127, 0, 0, 1], engine_port()));
    let mut stream = TcpStream::connect_timeout(&addr, timeout).ok()?;
    stream.set_read_timeout(Some(timeout)).ok()?;
    stream.set_write_timeout(Some(timeout)).ok()?;
    let body = if method == "POST" { "{}" } else { "" };
    let port = engine_port();
    let auth = match token {
        Some(t) if !t.is_empty() => format!("X-SR-Token: {t}\r\n"),
        _ => String::new(),
    };
    let req = format!(
        "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nContent-Type: application/json\r\n{auth}Content-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    stream.write_all(req.as_bytes()).ok()?;
    let mut resp = String::new();
    stream.read_to_string(&mut resp).ok()?;
    Some(resp)
}

fn read_engine_token(data_dir: &str) -> String {
    std::fs::read_to_string(std::path::Path::new(data_dir).join(".engine_token"))
        .unwrap_or_default()
        .trim()
        .to_string()
}

fn engine_alive() -> bool {
    engine_http("GET", "/api/ping", None, Duration::from_millis(800))
        .map(|r| r.contains("\"StreamRecorder\""))
        .unwrap_or(false)
}

fn port_in_use() -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], engine_port()));
    TcpStream::connect_timeout(&addr, Duration::from_millis(400)).is_ok()
}

// ------------------------------------------------------------------ datos y motor

/// Carpeta de datos (config.yaml, urls.txt...):
/// 1) variable STREAMRECORDER_DATA, 2) junto al .exe si ya hay config.yaml (instalación portable),
/// 3) %APPDATA%\StreamRecorder — separada de la carpeta del programa (%LOCALAPPDATA%\StreamRecorder)
///    para que desinstalar o actualizar nunca toque la configuración.
fn resolve_data_dir(app: &AppHandle) -> PathBuf {
    if let Ok(dir) = std::env::var("STREAMRECORDER_DATA") {
        return PathBuf::from(dir);
    }
    if let Some(exe_dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(|d| d.to_path_buf())) {
        if exe_dir.join("config.yaml").exists() {
            return exe_dir;
        }
    }
    app.path()
        .data_dir()
        .map(|d| d.join("StreamRecorder"))
        .unwrap_or_else(|_| PathBuf::from("."))
}

fn set_engine_error(app: &AppHandle, msg: Option<String>) {
    let state = app.state::<AppState>();
    *state.engine_error.lock().unwrap() = msg.clone();
    let _ = app.emit("engine-status", msg);
}

/// PATH para el motor en macOS: Finder no da el PATH del shell, y ffmpeg suele estar en Homebrew.
#[cfg(target_os = "macos")]
fn engine_path() -> String {
    let mut dirs: Vec<String> = ["/opt/homebrew/bin", "/usr/local/bin", "/opt/local/bin"]
        .iter()
        .map(|d| d.to_string())
        .collect();
    for part in std::env::var("PATH").unwrap_or_default().split(':') {
        if !part.is_empty() && !dirs.iter().any(|d| d.as_str() == part) {
            dirs.push(part.to_string());
        }
    }
    dirs.join(":")
}

fn start_engine(app: &AppHandle) {
    let state = app.state::<AppState>();
    let data_dir = resolve_data_dir(app);
    let _ = std::fs::create_dir_all(&data_dir);
    *state.data_dir.lock().unwrap() = data_dir.clone();
    let generation = state.engine_generation.fetch_add(1, Ordering::SeqCst) + 1;

    if engine_alive() {
        // Ya hay un motor funcionando (p. ej. arrancado a mano): se reutiliza.
        state.engine_running.store(true, Ordering::SeqCst);
        set_engine_error(app, None);
        return;
    }
    if port_in_use() {
        set_engine_error(
            app,
            Some(format!("engine.portBusy|{}", engine_port())),
        );
        return;
    }

    let args = vec![
        "--data-dir".to_string(),
        data_dir.to_string_lossy().to_string(),
        "--port".to_string(),
        engine_port().to_string(),
    ];
    // En desarrollo se puede usar el motor Python directamente: STREAMRECORDER_ENGINE_PY=ruta/engine.py
    #[cfg(windows)]
    let python = "python";
    #[cfg(not(windows))]
    let python = "python3";
    let command = match std::env::var("STREAMRECORDER_ENGINE_PY") {
        Ok(script) => {
            let mut all = vec![script];
            all.extend(args);
            Ok(app.shell().command(python).args(all))
        }
        Err(_) => app.shell().sidecar(ENGINE_SIDECAR).map(|c| c.args(args)),
    };
    // ffmpeg integrado en el programa (recursos del instalador)
    let ffmpeg_dir = app
        .path()
        .resource_dir()
        .map(|d| d.join("ffmpeg"))
        .unwrap_or_default();
    // Windows devuelve la ruta con prefijo \\?\ (ruta extendida): funciona, pero se ve feo en Ajustes
    let ffmpeg_dir = ffmpeg_dir.to_string_lossy().trim_start_matches(r"\\?\").to_string();
    let command = command.map(|c| c.env("SR_FFMPEG_DIR", ffmpeg_dir));
    // macOS: al abrir la app desde el Finder no se hereda el PATH del shell, así que Homebrew
    // (/opt/homebrew/bin) no aparecería y ffmpeg "no existiría" para el motor.
    #[cfg(target_os = "macos")]
    let command = command.map(|c| c.env("PATH", engine_path()));
    let command = match command {
        Ok(c) => c,
        Err(e) => {
            set_engine_error(app, Some(format!("engine.notFound|{e}")));
            return;
        }
    };
    match command.spawn() {
        Ok((mut rx, child)) => {
            *state.child.lock().unwrap() = Some(child);
            state.engine_running.store(true, Ordering::SeqCst);
            set_engine_error(app, None);
            let handle = app.clone();
            // Lo que el motor escriba por consola (fallos del lanzador de PyInstaller, avisos de
            // macOS al bloquear el binario...) se guarda aquí: es lo único que queda cuando el
            // motor no llega ni a escribir logs/engine.log.
            let sidecar_log = data_dir.join("logs").join("engine-sidecar.log");
            tauri::async_runtime::spawn(async move {
                let mut recent: Vec<String> = Vec::new();
                while let Some(event) = rx.recv().await {
                    match event {
                        CommandEvent::Stdout(line) | CommandEvent::Stderr(line) => {
                            let text = String::from_utf8_lossy(&line).trim_end().to_string();
                            if text.is_empty() {
                                continue;
                            }
                            recent.push(text.clone());
                            if recent.len() > 12 {
                                recent.remove(0);
                            }
                            if let Some(dir) = sidecar_log.parent() {
                                let _ = std::fs::create_dir_all(dir);
                            }
                            if let Ok(mut f) = std::fs::OpenOptions::new()
                                .create(true)
                                .append(true)
                                .open(&sidecar_log)
                            {
                                let _ = writeln!(f, "{text}");
                            }
                        }
                        CommandEvent::Terminated(payload) => {
                            let st = handle.state::<AppState>();
                            // Si ya se arrancó otro motor (reinicio), este proceso es el anterior:
                            // no debe marcar como caído al nuevo ni borrar su child.
                            if st.engine_generation.load(Ordering::SeqCst) != generation {
                                break;
                            }
                            st.engine_running.store(false, Ordering::SeqCst);
                            *st.child.lock().unwrap() = None;
                            if !st.quitting.load(Ordering::SeqCst) {
                                let detail = recent.join(" | ");
                                let code = payload
                                    .code
                                    .map(|c| c.to_string())
                                    .unwrap_or_else(|| "?".to_string());
                                set_engine_error(
                                    &handle,
                                    Some(format!("engine.exit|{code}|{detail}")),
                                );
                            }
                            break;
                        }
                        _ => {}
                    }
                }
            });
        }
        Err(e) => set_engine_error(app, Some(format!("engine.spawnFailed|{e}"))),
    }
}

/// Cierre ordenado: el motor cierra las grabaciones (quedan para renderizar al abrir) y sale.
fn shutdown_engine(app: &AppHandle) {
    let state = app.state::<AppState>();
    let owned = state.child.lock().unwrap().is_some();
    if !owned {
        return; // motor ajeno (reutilizado): no lo cerramos
    }
    let data_dir = state.data_dir.lock().unwrap().to_string_lossy().to_string();
    let _ = engine_http("POST", "/api/shutdown", Some(&read_engine_token(&data_dir)), Duration::from_secs(3));
    let deadline = Instant::now() + Duration::from_secs(25);
    while Instant::now() < deadline && state.engine_running.load(Ordering::SeqCst) {
        std::thread::sleep(Duration::from_millis(200));
    }
    if let Some(child) = state.child.lock().unwrap().take() {
        // El motor empaquetado son dos procesos (lanzador + motor) y puede tener ffmpeg en marcha:
        // se cierra el árbol entero; matar solo el lanzador dejaba el motor huérfano.
        kill_tree(child.pid());
        let _ = child.kill();
    }
}

#[cfg(windows)]
fn kill_tree(pid: u32) {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let _ = std::process::Command::new("taskkill")
        .args(["/PID", &pid.to_string(), "/T", "/F"])
        .creation_flags(CREATE_NO_WINDOW)
        .status();
}

#[cfg(not(windows))]
fn kill_tree(_pid: u32) {}

fn quit_app(app: &AppHandle) {
    let state = app.state::<AppState>();
    if state.quitting.swap(true, Ordering::SeqCst) {
        return;
    }
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.hide();
    }
    let handle = app.clone();
    std::thread::spawn(move || {
        shutdown_engine(&handle);
        handle.exit(0);
    });
}

fn show_main(app: &AppHandle) {
    // Se hace en el siguiente ciclo del hilo principal: si se llama desde dentro de otro mensaje
    // de Windows (p. ej. el aviso de la instancia única), ShowWindow no tiene efecto.
    let handle = app.clone();
    let _ = app.run_on_main_thread(move || {
        if let Some(w) = handle.get_webview_window("main") {
            let _ = w.unminimize();
            let _ = w.show();
            let _ = w.set_focus();
        }
    });
}

// ------------------------------------------------------------------ comandos para la interfaz

#[tauri::command]
fn engine_info(state: tauri::State<AppState>) -> EngineInfo {
    let data_dir = state.data_dir.lock().unwrap().to_string_lossy().to_string();
    EngineInfo {
        base_url: format!("http://127.0.0.1:{}", engine_port()),
        token: read_engine_token(&data_dir),
        data_dir,
        error: state.engine_error.lock().unwrap().clone(),
    }
}

#[tauri::command]
async fn restart_engine(app: AppHandle) -> Result<(), String> {
    // Pulsar Reintentar varias veces arrancaba varios motores a la vez: solo uno a la vez
    if app.state::<AppState>().restarting.swap(true, Ordering::SeqCst) {
        return Err("engine.restarting".to_string());
    }
    let handle = app.clone();
    let result = tauri::async_runtime::spawn_blocking(move || {
        shutdown_engine(&handle);
        start_engine(&handle);
    })
    .await;
    app.state::<AppState>().restarting.store(false, Ordering::SeqCst);
    result.map_err(|e| e.to_string())
}

#[tauri::command]
fn set_close_to_tray(state: tauri::State<AppState>, enabled: bool) {
    state.close_to_tray.store(enabled, Ordering::SeqCst);
}

/// Texto del icono de la bandeja: estado de la vigilancia y grabaciones activas.
#[tauri::command]
fn set_tray_status(app: tauri::AppHandle, text: String) {
    if let Some(tray) = app.tray_by_id("main") {
        let _ = tray.set_tooltip(Some(&text));
    }
}

/// Cierra el motor antes de instalar una actualización: si sigue en marcha, el instalador
/// de Windows no puede sobrescribir StreamRecorderEngine.exe.
#[tauri::command]
async fn stop_engine(app: AppHandle) -> Result<(), String> {
    tauri::async_runtime::spawn_blocking(move || shutdown_engine(&app))
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn quit(app: AppHandle) {
    quit_app(&app);
}

// ------------------------------------------------------------------ bandeja

/// Textos del menú de la bandeja en el idioma pedido.
fn tray_labels(lang: &str) -> [&'static str; 3] {
    if lang == "en" {
        ["Open StreamRecorder", "Start / stop watching", "Quit (stops recordings)"]
    } else {
        ["Abrir StreamRecorder", "Iniciar / detener vigilancia", "Salir (detiene grabaciones)"]
    }
}

fn build_tray_menu(app: &AppHandle, lang: &str, labels: Option<Vec<String>>) -> tauri::Result<Menu<tauri::Wry>> {
    let fallback = tray_labels(lang);
    let owned: Vec<String> = labels
        .filter(|items| items.len() == 3)
        .unwrap_or_else(|| fallback.iter().map(|s| s.to_string()).collect());
    let [open_text, toggle_text, quit_text] = [
        owned[0].as_str(),
        owned[1].as_str(),
        owned[2].as_str(),
    ];
    let open = MenuItem::with_id(app, "open", open_text, true, None::<&str>)?;
    let toggle = MenuItem::with_id(app, "toggle", toggle_text, true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let quit_item = MenuItem::with_id(app, "quit", quit_text, true, None::<&str>)?;
    Menu::with_items(app, &[&open, &toggle, &sep, &quit_item])
}

/// Cambia el idioma de la bandeja del sistema (lo llama la interfaz al cambiar Ajustes).
/// Los textos llegan ya traducidos desde la interfaz para que añadir idiomas no toque Rust.
#[tauri::command]
fn set_language(app: AppHandle, lang: String, labels: Option<Vec<String>>) {
    let code = if lang == "en" { "en" } else { "es" };
    if let Ok(menu) = build_tray_menu(&app, code, labels) {
        if let Some(tray) = app.tray_by_id("main") {
            let _ = tray.set_menu(Some(menu));
        }
    }
}

// ------------------------------------------------------------------ arranque

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_main(app)))
        .plugin(tauri_plugin_shell::init())
        .plugin(
            tauri_plugin_autostart::Builder::new()
                .args(["--minimized"])
                .build(),
        )
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_process::init())
        .plugin(tauri_plugin_clipboard_manager::init())
        .manage(AppState {
            close_to_tray: AtomicBool::new(true),
            ..Default::default()
        })
        .setup(|app| {
            let handle = app.handle().clone();

            // Bandeja del sistema
            let menu = build_tray_menu(app.handle(), "es", None)?;
            TrayIconBuilder::with_id("main")
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("StreamRecorder")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(|app, event| match event.id().as_ref() {
                    "open" => show_main(app),
                    "toggle" => {
                        let _ = app.emit("tray-toggle-recording", ());
                    }
                    "quit" => quit_app(app),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                        show_main(tray.app_handle());
                    }
                })
                .build(app)?;

            // Ventana: se muestra salvo arranque con Windows (--minimized)
            if !std::env::args().any(|a| a == "--minimized") {
                show_main(&handle);
            }

            // Motor en segundo plano (no bloquea la ventana)
            std::thread::spawn(move || start_engine(&handle));
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                let app = window.app_handle();
                let state = app.state::<AppState>();
                api.prevent_close();
                if state.close_to_tray.load(Ordering::SeqCst) && !state.quitting.load(Ordering::SeqCst) {
                    let _ = window.hide();
                } else {
                    quit_app(app);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            engine_info,
            restart_engine,
            stop_engine,
            set_close_to_tray,
            set_tray_status,
            set_language,
            quit
        ])
        .run(tauri::generate_context!())
        .expect("error al iniciar StreamRecorder");
}
