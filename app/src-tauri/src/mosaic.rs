//! Mosaico: varios directos a la vez, cada uno en su propio mpv (ligero, sin skin) dentro de una
//! ventana hija colocada sobre su casilla de la interfaz. El audio solo suena en la casilla elegida.

use std::fs::{File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::process::{Child, Command};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{json, Value};
use tauri::{AppHandle, Manager};

use crate::mpv::{kill_tree, mpv_dir, on_main, tie_to_app, win, Rect};

struct Tile {
    child: Child,
    host: isize,
    writer: File,
    reader: BufReader<File>,
}

#[derive(Default)]
pub struct MosaicState {
    tiles: Mutex<Vec<Option<Tile>>>,
    counter: AtomicU64,
}

#[derive(Deserialize)]
pub struct TileSpec {
    url: String,
    user_agent: Option<String>,
    referrer: Option<String>,
    rect: Rect,
}

impl Tile {
    fn command(&mut self, args: Value) -> Result<Value, String> {
        static NEXT: AtomicU64 = AtomicU64::new(1);
        let id = NEXT.fetch_add(1, Ordering::SeqCst);
        let line = json!({ "command": args, "request_id": id }).to_string() + "\n";
        self.writer.write_all(line.as_bytes()).map_err(|e| e.to_string())?;
        let mut buf = String::new();
        let deadline = Instant::now() + Duration::from_secs(5);
        loop {
            buf.clear();
            if self.reader.read_line(&mut buf).map_err(|e| e.to_string())? == 0 {
                return Err("mpv se cerró.".into());
            }
            if let Ok(v) = serde_json::from_str::<Value>(&buf) {
                if v.get("request_id").and_then(Value::as_u64) == Some(id) {
                    return Ok(v.get("data").cloned().unwrap_or(Value::Null));
                }
            }
            if Instant::now() > deadline {
                return Err("mpv no responde.".into());
            }
        }
    }

    fn alive(&mut self) -> bool {
        self.child.try_wait().ok().flatten().is_none()
    }
}

fn open_pipe(name: &str, deadline: Instant) -> Result<File, String> {
    loop {
        match OpenOptions::new().read(true).write(true).open(name) {
            Ok(f) => return Ok(f),
            Err(e) if Instant::now() > deadline => return Err(format!("mpv no respondió: {e}")),
            Err(_) => std::thread::sleep(Duration::from_millis(50)),
        }
    }
}

impl MosaicState {
    fn spawn(&self, app: &AppHandle, parent: isize, spec: &TileSpec, muted: bool, volume: f64) -> Result<Tile, String> {
        let dir = mpv_dir(app).ok_or("El reproductor mpv no está en el programa.")?;
        let host = on_main(app, move || win::create_host(parent)).ok_or("No se pudo crear la casilla.")?;
        if host == 0 {
            return Err("No se pudo crear la casilla.".into());
        }
        let r = spec.rect;
        let _ = on_main(app, move || win::place(host, r.x, r.y, r.w, r.h));
        let n = self.counter.fetch_add(1, Ordering::SeqCst);
        let pipe = format!(r"\\.\pipe\streamrecorder-mosaic-{}-{}", std::process::id(), n);
        let mut cmd = Command::new(dir.join("mpv.exe"));
        cmd.args([
            format!("--wid={host}"),
            format!("--input-ipc-server={pipe}"),
            "--no-config".into(),
            "--force-window=yes".into(),
            "--idle=no".into(),
            "--keep-open=no".into(),
            "--osc=no".into(),
            "--osd-level=0".into(),
            "--hwdec=auto-safe".into(),
            "--ytdl=no".into(),
            "--input-default-bindings=no".into(),
            "--input-vo-keyboard=no".into(),
            "--input-cursor=no".into(),
            "--cursor-autohide=no".into(),
            "--background-color=#000000".into(),
            format!("--mute={}", if muted { "yes" } else { "no" }),
            format!("--volume={volume:.0}"),
        ]);
        if let Some(ua) = spec.user_agent.as_deref().filter(|v| !v.is_empty()) {
            cmd.arg(format!("--user-agent={ua}"));
        }
        if let Some(rf) = spec.referrer.as_deref().filter(|v| !v.is_empty()) {
            cmd.arg(format!("--referrer={rf}"));
        }
        cmd.arg("--").arg(&spec.url);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            cmd.creation_flags(0x0800_0000);
        }
        let child = match cmd.spawn() {
            Ok(c) => c,
            Err(e) => {
                let _ = on_main(app, move || win::destroy(host));
                return Err(format!("No se pudo abrir mpv: {e}"));
            }
        };
        #[cfg(windows)]
        tie_to_app(&child);
        let mut tile = match open_pipe(&pipe, Instant::now() + Duration::from_secs(8)).and_then(|p| {
            let writer = p.try_clone().map_err(|e| e.to_string())?;
            Ok((writer, BufReader::new(p)))
        }) {
            Ok((writer, reader)) => Tile { child, host, writer, reader },
            Err(e) => {
                let mut c = child;
                let _ = c.kill();
                let _ = on_main(app, move || win::destroy(host));
                return Err(e);
            }
        };
        let _ = tile.command(json!(["disable_event", "all"]));
        Ok(tile)
    }

    fn close_tile(app: &AppHandle, t: Tile) {
        let mut t = t;
        let _ = t.child.kill();
        let host = t.host;
        let _ = on_main(app, move || win::destroy(host));
    }

    pub fn shutdown(&self, app: &AppHandle) {
        let tiles: Vec<Tile> = self.tiles.lock().unwrap().drain(..).flatten().collect();
        for t in tiles {
            kill_tree(t.child.id());
            Self::close_tile(app, t);
        }
    }
}

/// Abre el mosaico (cierra el anterior). Devuelve, por casilla, el error si no se pudo abrir.
#[tauri::command]
pub async fn mosaic_open(app: AppHandle, tiles: Vec<TileSpec>, audio: Option<usize>, volume: f64) -> Result<Vec<Option<String>>, String> {
    let state = app.state::<MosaicState>();
    state.shutdown(&app);
    let parent = app
        .get_webview_window("main")
        .ok_or("No hay ventana principal.")?
        .hwnd()
        .map_err(|e| e.to_string())?
        .0 as isize;
    let mut errors = Vec::new();
    let mut opened = Vec::new();
    for (i, spec) in tiles.iter().enumerate() {
        if spec.url.is_empty() {
            opened.push(None);
            errors.push(None);
            continue;
        }
        match state.spawn(&app, parent, spec, audio != Some(i), volume) {
            Ok(t) => {
                opened.push(Some(t));
                errors.push(None);
            }
            Err(e) => {
                opened.push(None);
                errors.push(Some(e));
            }
        }
    }
    *state.tiles.lock().unwrap() = opened;
    Ok(errors)
}

/// Añade un directo al mosaico abierto sin tocar los demás. Devuelve su posición (la que usan
/// `mosaic_rects`, `mosaic_audio` y `mosaic_close_tile`).
#[tauri::command]
pub async fn mosaic_add(app: AppHandle, tile: TileSpec, muted: bool, volume: f64) -> Result<usize, String> {
    let state = app.state::<MosaicState>();
    let parent = app
        .get_webview_window("main")
        .ok_or("No hay ventana principal.")?
        .hwnd()
        .map_err(|e| e.to_string())?
        .0 as isize;
    let t = state.spawn(&app, parent, &tile, muted, volume)?;
    let mut tiles = state.tiles.lock().unwrap();
    tiles.push(Some(t));
    Ok(tiles.len() - 1)
}

#[tauri::command]
pub async fn mosaic_rects(app: AppHandle, rects: Vec<Rect>) {
    let hosts: Vec<Option<isize>> = app.state::<MosaicState>().tiles.lock().unwrap().iter().map(|t| t.as_ref().map(|t| t.host)).collect();
    let _ = app.run_on_main_thread(move || {
        for (h, r) in hosts.iter().zip(rects.iter()) {
            if let Some(h) = h {
                win::place(*h, r.x, r.y, r.w, r.h);
            }
        }
    });
}

/// Deja sonar solo la casilla `index` (None = todas en silencio).
#[tauri::command]
pub async fn mosaic_audio(app: AppHandle, index: Option<usize>, volume: f64) -> Result<(), String> {
    let state = app.state::<MosaicState>();
    let mut tiles = state.tiles.lock().unwrap();
    for (i, t) in tiles.iter_mut().enumerate() {
        if let Some(t) = t {
            let _ = t.command(json!(["set_property", "mute", index != Some(i)]));
            let _ = t.command(json!(["set_property", "volume", volume]));
        }
    }
    Ok(())
}

/// Qué casillas siguen reproduciendo (un directo que termina cierra su mpv).
#[tauri::command]
pub async fn mosaic_status(app: AppHandle) -> Vec<bool> {
    let state = app.state::<MosaicState>();
    let mut tiles = state.tiles.lock().unwrap();
    tiles.iter_mut().map(|t| t.as_mut().map(|t| t.alive()).unwrap_or(false)).collect()
}

#[tauri::command]
pub async fn mosaic_close_tile(app: AppHandle, index: usize) {
    let state = app.state::<MosaicState>();
    let t = state.tiles.lock().unwrap().get_mut(index).and_then(|t| t.take());
    if let Some(t) = t {
        MosaicState::close_tile(&app, t);
    }
}

#[tauri::command]
pub async fn mosaic_close(app: AppHandle) {
    app.state::<MosaicState>().shutdown(&app);
}
