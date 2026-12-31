# Isolated build helper only. Do not build/install without owner approval.
FROM ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f
USER root
# Context is ONLY the 28 locked/signed APKs and SHA256SUMS, never the workspace/PKI.
# Package filenames, versions and SHA-256 are frozen in builder-apks.lock.json.
# hadolint ignore=DL3018
RUN --mount=type=bind,source=.,target=/build-apks,readonly \
    cd /build-apks \
    && sha256sum -c SHA256SUMS \
    && test "$(find . -maxdepth 1 -name '*.apk' -type f | wc -l)" -eq "$(wc -l < SHA256SUMS)" \
    && apk add --no-cache --no-network ./*.apk
USER mosquitto:mosquitto
ENTRYPOINT ["/usr/bin/cc"]
