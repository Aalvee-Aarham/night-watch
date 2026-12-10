#![recursion_limit = "512"]
mod compiler;
mod engine;
mod error;
mod fallback;
mod fallback_facts;
mod llm;
mod night;
mod routes;
mod validate;

use axum::serve::ListenerExt;

/// Load KEY=VALUE lines from the env file (local dev); real env vars win.
fn load_env_file() {
    let path = std::env::var("ENV_FILE").unwrap_or_else(|_| "../env".into());
    for p in [path.as_str(), "env"] {
        if let Ok(t) = std::fs::read_to_string(p) {
            for line in t.lines() {
                if let Some((k, v)) = line.split_once('=') {
                    let k = k.trim();
                    if !k.is_empty() && !k.starts_with('#') && std::env::var(k).is_err() {
                        std::env::set_var(k, v.trim().trim_matches('"'));
                    }
                }
            }
            return;
        }
    }
}

#[tokio::main]
async fn main() {
    load_env_file();
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".into());
    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}"))
        .await
        .expect("bind")
        .tap_io(|tcp| {
            let _ = tcp.set_nodelay(true);
        });
    let lanes: Vec<String> = llm::lanes()
        .iter()
        .map(|l| format!("{}:{}", l.name, l.model))
        .collect();
    println!(
        "listening on :{port} lanes={lanes:?} cached_rules={}",
        compiler::cached_count()
    );
    axum::serve(listener, routes::router())
        .with_graceful_shutdown(shutdown())
        .await
        .expect("serve");
}

async fn shutdown() {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{signal, SignalKind};
        let mut term = signal(SignalKind::terminate()).expect("sigterm");
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = term.recv() => {}
        }
    }
    #[cfg(not(unix))]
    let _ = tokio::signal::ctrl_c().await;
}
