//! Desktop shell. Its only jobs here: start the engine as a child process, tell the
//! UI where it listens, open the window, and stop the engine on exit. All map logic
//! lives in the engine.

use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};

use serde::Serialize;
use tauri::{Manager, RunEvent, State, WebviewWindowBuilder};

const TOKEN_ENV: &str = "SAEARTH_RPC_TOKEN";
const PYTHON_ENV: &str = "SAEARTH_PYTHON";

#[derive(Clone)]
enum Status {
    Starting,
    Ready(String),
    Failed(String),
}

struct Engine {
    status: Arc<Mutex<Status>>,
    // Held so the engine's stdin stays open: it exits when that pipe closes.
    child: Mutex<Option<Child>>,
}

#[derive(Serialize)]
struct Endpoint {
    state: &'static str,
    url: Option<String>,
    error: Option<String>,
}

/// Polled by the UI until the engine is ready.
#[tauri::command]
fn engine_endpoint(engine: State<'_, Engine>) -> Endpoint {
    let status = engine.status.lock().unwrap().clone();
    match status {
        Status::Starting => Endpoint { state: "starting", url: None, error: None },
        Status::Ready(url) => Endpoint { state: "ready", url: Some(url), error: None },
        Status::Failed(error) => Endpoint { state: "failed", url: None, error: Some(error) },
    }
}

/// In development the engine runs from the project virtual environment
/// (tools/dev.py sets SAEARTH_PYTHON). The packaged application runs the engine in
/// the `engine` folder beside the app executable (tools/package.py lays it out so,
/// with the tool's `data` folder beside both); an engine next to the app executable
/// is accepted too.
fn engine_command() -> Result<Command, String> {
    if cfg!(debug_assertions) {
        let python = std::env::var(PYTHON_ENV).map_err(|_| {
            format!("{PYTHON_ENV} is not set. Start the app with: python tools/dev.py app dev")
        })?;
        let mut command = Command::new(python);
        command.args(["-m", "saearth"]);
        Ok(command)
    } else {
        let exe = std::env::current_exe().map_err(|error| error.to_string())?;
        let folder = exe.parent().ok_or("the app executable has no folder")?;
        let name = if cfg!(windows) { "saearth.exe" } else { "saearth" };
        let packaged = folder.join("engine").join(name);
        let beside = folder.join(name);
        let program = if packaged.is_file() { packaged.clone() } else { beside };
        if !program.is_file() {
            // The usual cause: the app was started from inside the downloaded zip, so
            // Windows unpacked this one file alone.
            return Err(format!(
                "The engine was not found at {}. Unzip the whole SAndbox Earth folder \
                 first, then start the app from inside it.",
                packaged.display()
            ));
        }
        Ok(Command::new(program))
    }
}

fn new_token() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|error| error.to_string())?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}

fn start_engine(status: Arc<Mutex<Status>>) -> Result<Child, String> {
    let token = new_token()?;
    let mut command = engine_command()?;
    command
        .args(["serve", "--exit-with-parent"])
        .env(TOKEN_ENV, &token)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command
        .spawn()
        .map_err(|error| format!("could not start the engine: {error}"))?;
    let stdout = child.stdout.take().ok_or("the engine has no stdout")?;

    // The engine announces its port as one JSON line on stdout.
    std::thread::spawn(move || {
        let mut lines = BufReader::new(stdout).lines();
        let port = lines
            .next()
            .and_then(|line| line.ok())
            .and_then(|line| serde_json::from_str::<serde_json::Value>(&line).ok())
            .and_then(|message| message.get("port").and_then(|port| port.as_u64()));
        *status.lock().unwrap() = match port {
            Some(port) => Status::Ready(format!("ws://127.0.0.1:{port}/?token={token}")),
            None => Status::Failed("the engine exited before it was ready".into()),
        };
        // Keep draining so the engine can never block on a full pipe.
        for _ in lines {}
    });
    Ok(child)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        // Native folder and file dialogs; links open in the system browser.
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let status = Arc::new(Mutex::new(Status::Starting));
            let child = match start_engine(status.clone()) {
                Ok(child) => Some(child),
                Err(error) => {
                    *status.lock().unwrap() = Status::Failed(error);
                    None
                }
            };
            app.manage(Engine { status, child: Mutex::new(child) });
            // The window is opened here rather than from the config so that it names
            // the app in its User-Agent: the 2D map shows OpenStreetMap's own tiles,
            // and their tile usage policy asks every app to identify itself
            // (docs/decisions/0008-data-sources.md, 2026-11-30). The version is the
            // app's own, so it follows every release.
            let window = app
                .config()
                .app
                .windows
                .first()
                .cloned()
                .ok_or("tauri.conf.json defines no window")?;
            let agent = format!("SAndboxEarth/{}", app.package_info().version);
            WebviewWindowBuilder::from_config(app.handle(), &window)?
                .user_agent(&agent)
                .build()?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![engine_endpoint])
        .build(tauri::generate_context!())
        .expect("error while building the application");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(mut child) = handle.state::<Engine>().child.lock().unwrap().take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    });
}
