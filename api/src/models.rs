use serde::{Deserialize, Serialize};

// Add #[serde(deny_unknown_fields)] only if SPEC.md says unknown fields must be rejected.
// `Option<T>` accepts both a missing key and null; use a plain `T` for required fields.
// Integers deserialize strictly: "5" and 5.5 are rejected for i64, as most specs want.
#[derive(Deserialize)]
pub struct NewItem {
    pub name: String,
    pub qty: i64,
}

#[derive(Serialize, Clone)]
pub struct Item {
    pub id: u64,
    pub name: String,
    pub qty: i64,
}
