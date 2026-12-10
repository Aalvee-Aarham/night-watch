FROM rust:1-bookworm AS build
WORKDIR /src
# Dependency layer: rebuilt only when Cargo.toml / Cargo.lock change.
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo 'fn main() {}' > src/main.rs && cargo build --release
COPY src ./src
# touch: copied files can be older than the dummy build, and cargo would ship the dummy binary.
RUN touch src/main.rs && cargo build --release

FROM gcr.io/distroless/cc-debian12
COPY --from=build /src/target/release/api /api
ENV PORT=8080
EXPOSE 8080
ENTRYPOINT ["/api"]
