mod error;
mod llm;
mod models;
mod routes;

use axum::serve::ListenerExt;

#[tokio::main]
async fn main() {
    let port = std::env::var("PORT").unwrap_or_else(|_| "8080".into());    let listener = tokio::net::TcpListener::bind(format!("0.0.0.0:{port}"))
        .await
        .expect("bind")
        .tap_io(|tcp| {
            let _ = tcp.set_nodelay(true); // small JSON responses: don't wait on Nagle
        });
    let (providers, cached) = llm::llm().ready();
    println!("listening on :{port}  llm providers={providers} cached={cached}");
    axum::serve(listener, routes::router())
        .with_graceful_shutdown(shutdown())
        .await
        .expect("serve");
}

// Containers send SIGTERM; as PID 1 we'd otherwise ignore it and every redeploy would stall.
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
