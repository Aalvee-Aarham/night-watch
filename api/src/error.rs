#![allow(dead_code)] // template helpers a given spec may not use

use axum::{
    extract::{
        rejection::{JsonRejection, PathRejection, QueryRejection},
        FromRequest, FromRequestParts,
    },
    http::StatusCode,
    response::{IntoResponse, Response},
    Json,
};
use serde_json::{json, Value};

/// Status for malformed JSON, missing / ill-typed fields, bad path or query values. SPEC.md decides: 400 or 422.
pub const VALIDATION_STATUS: StatusCode = StatusCode::BAD_REQUEST;

/// The ONLY place that decides the error body. Make it match SPEC.md's error format exactly.
fn shape(_status: StatusCode, message: &str) -> Value {
    json!({ "error": message })
}

#[derive(Debug)]
pub struct ApiError(pub StatusCode, pub String);

impl ApiError {
    pub fn invalid(m: impl Into<String>) -> Self {
        Self(VALIDATION_STATUS, m.into())
    }
    pub fn not_found(m: impl Into<String>) -> Self {
        Self(StatusCode::NOT_FOUND, m.into())
    }
    pub fn conflict(m: impl Into<String>) -> Self {
        Self(StatusCode::CONFLICT, m.into())
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let body = shape(self.0, &self.1);
        (self.0, Json(body)).into_response()
    }
}

// axum's own rejections are plain text with 400/415/422. Route them all through ApiError.
impl From<JsonRejection> for ApiError {
    fn from(r: JsonRejection) -> Self {
        let status = if r.status() == StatusCode::PAYLOAD_TOO_LARGE {
            r.status()
        } else {
            VALIDATION_STATUS
        };
        Self(status, "invalid JSON body".into())
    }
}
impl From<PathRejection> for ApiError {
    fn from(_: PathRejection) -> Self {
        Self(VALIDATION_STATUS, "invalid path parameter".into())
    }
}
impl From<QueryRejection> for ApiError {
    fn from(_: QueryRejection) -> Self {
        Self(VALIDATION_STATUS, "invalid query parameter".into())
    }
}

/// Use these instead of `axum::Json` / `Path` / `Query` in handler arguments.
#[derive(FromRequest)]
#[from_request(via(axum::Json), rejection(ApiError))]
pub struct ApiJson<T>(pub T);

#[derive(FromRequestParts)]
#[from_request(via(axum::extract::Path), rejection(ApiError))]
pub struct ApiPath<T>(pub T);

#[derive(FromRequestParts)]
#[from_request(via(axum::extract::Query), rejection(ApiError))]
pub struct ApiQuery<T>(pub T);

pub async fn not_found() -> ApiError {
    ApiError::not_found("route not found")
}

pub async fn method_not_allowed() -> ApiError {
    ApiError(StatusCode::METHOD_NOT_ALLOWED, "method not allowed".into())
}

pub fn panic_response(_: Box<dyn std::any::Any + Send + 'static>) -> Response {
    ApiError(StatusCode::INTERNAL_SERVER_ERROR, "internal error".into()).into_response()
}
