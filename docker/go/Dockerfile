# Build context: ../RealityEngine_GO, with the additional context `ci` = this
# repository (docker-compose.yml: additional_contexts).
# Dockerfile referenced from: RealityEngine_CI/docker/go/Dockerfile
#
# The Go engine, a non-voting conformance follower (RealityEngine_CI#968,
# RealityEngine_GO CLAUDE.md), in the docker lane beside rust-1. One image, two
# services, as re-rust: `reality-engine` (the RE) and `perception-engine` (the
# PE). No third-party modules: go.mod has no requirements, so nothing is
# downloaded. The toolchain is the one .go-version names, GOTOOLCHAIN=local.
#
# Lane TLS: crypto/tls cannot restrict TLS 1.3 suites, so a Go listener is never
# the public one on the lane (RealityEngine_GO#6; TRANSPORT_SECURITY.md, Go
# services). The entrypoint keeps it on the container's loopback and runs
# scripts/lib/tls_front.py on the service port, as follower-instance.sh does on
# the native lane. Off the lane, Go binds 0.0.0.0 itself (RE_BIND_HOST).
#
# ── Stage 1: Build ─────────────────────────────────────────────────────────
FROM golang:1.27.3-bookworm AS build
ENV GOTOOLCHAIN=local CGO_ENABLED=0 GOFLAGS=-trimpath
WORKDIR /build
COPY go.mod .go-version ./
COPY cmd/ cmd/
COPY internal/ internal/
RUN test "$(go env GOVERSION)" = "go$(cat .go-version)" && \
    go build -o /out/ ./cmd/reality-engine ./cmd/perception-engine

# ── Stage 2: Runtime ────────────────────────────────────────────────────────
# Python 3.15+: tls_front.py sets the TLS 1.3 suites and groups, which older
# ssl modules cannot (it refuses to start without them). trixie's OpenSSL 3.5
# offers X25519MLKEM768, as the native front does.
FROM python:3.15.2-slim-trixie
# ca-certificates: the system roots for external parties. GNU wget for the
# healthcheck, which presents the instance certificate. bash: the entrypoint's
# `wait -n`.
RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates wget bash && \
    rm -rf /var/lib/apt/lists/* && \
    mkdir -p /app/bin /app/machines /app/front/scripts/lib /app/front/config && \
    groupadd -r -g 1001 appuser && \
    useradd -r -u 1001 -g appuser appuser && \
    chown -R appuser:appuser /app
WORKDIR /app
COPY --from=build /out/reality-engine /out/perception-engine /app/bin/
# tls_front.py reads the profile at <its dir>/../../config/transport-profile.json.
COPY --from=ci scripts/lib/tls_front.py /app/front/scripts/lib/tls_front.py
COPY --from=ci config/transport-profile.json /app/front/config/transport-profile.json
COPY --from=ci docker/go/entrypoint.sh /app/bin/entrypoint.sh
ENV VECTOR_DIMENSION=7680 \
    MACHINES_DIR=/app/machines \
    REALITY_ENGINE_PORT=3000 \
    PERCEPTION_ENGINE_PORT=3004
USER appuser
ENTRYPOINT ["/app/bin/entrypoint.sh"]
# The compose service supplies the component (re or pe).
CMD ["re"]
