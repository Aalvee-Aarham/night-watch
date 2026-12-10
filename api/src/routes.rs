use crate::error::{method_not_allowed, not_found, panic_response, ApiError, ApiJson, ApiPath};
use crate::models::{Item, NewItem};
use axum::{extract::State, http::StatusCode, routing::get, Json, Router};
use parking_lot::RwLock;
use std::{collections::BTreeMap, sync::Arc, time::Duration};
use tower_http::{catch_panic::CatchPanicLayer, timeout::TimeoutLayer};

/// Keep below the time limit in SPEC.md.
const REQUEST_TIMEOUT: Duration = Duration::from_secs(8);

// ponytail: in-memory store, lost on restart. Swap for rusqlite (WAL) only if the spec needs data to survive restarts.
#[derive(Default)]
struct Inner {
    items: BTreeMap<u64, Item>, // BTreeMap: lists come back in a stable, id-ascending order
    next_id: u64,
}
type Db = Arc<RwLock<Inner>>;

pub fn router() -> Router {
    Router::new()
        .route("/health", get(|| async { "ok" }))
        // DEMO routes: delete together with tests/hurl/demo.hurl once real routes exist.
        .route("/demo/items", get(list).post(create))
        .route("/demo/items/{id}", get(fetch))
        .fallback(not_found)
        .method_not_allowed_fallback(method_not_allowed)
        .layer(TimeoutLayer::with_status_code(
            StatusCode::REQUEST_TIMEOUT,
            REQUEST_TIMEOUT,
        ))
        .layer(CatchPanicLayer::custom(panic_response)) // outermost: a panic becomes a JSON 500
        .with_state(Db::default())
}

async fn create(
    State(db): State<Db>,
    ApiJson(b): ApiJson<NewItem>,
) -> Result<(StatusCode, Json<Item>), ApiError> {
    if b.name.trim().is_empty() || b.qty < 0 {
        return Err(ApiError::invalid("name must be non-empty and qty >= 0"));
    }
    let mut g = db.write(); // id assignment and insert happen under ONE lock
    g.next_id += 1;
    let item = Item {
        id: g.next_id,
        name: b.name,
        qty: b.qty,
    };
    g.items.insert(item.id, item.clone());
    Ok((StatusCode::CREATED, Json(item)))
}

async fn list(State(db): State<Db>) -> Json<Vec<Item>> {
    Json(db.read().items.values().cloned().collect())
}

async fn fetch(State(db): State<Db>, ApiPath(id): ApiPath<u64>) -> Result<Json<Item>, ApiError> {
    db.read()
        .items
        .get(&id)
        .cloned()
        .map(Json)
        .ok_or_else(|| ApiError::not_found("item not found"))
}
