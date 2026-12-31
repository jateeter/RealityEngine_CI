# Existing qualified broker includes the retained BusyBox/sqlite fixes.
# mqtt_gate_inputs is staged by prepare-mqtt-gate-build-inputs.py.
FROM ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f AS session-gate-build
USER root
COPY plugins/mqtt-session-gate/session_gate.c plugins/mqtt-session-gate/session_gate.h plugins/mqtt-session-gate/plugin.c /src/
# Versions/hashes are frozen in builder-apks.lock.json; apk verifies signatures.
# hadolint ignore=DL3018
RUN --mount=type=bind,from=mqtt_gate_inputs,target=/inputs,readonly \
    echo "f978f0f294d0cb88a0863b71ee6420ef7d8f7722d0f535ea742ad98775110205  /inputs/apks/SHA256SUMS" | sha256sum -c - \
    && cd /inputs/apks \
    && sha256sum -c SHA256SUMS \
    && test "$(find . -maxdepth 1 -name '*.apk' -type f | wc -l)" -eq "$(wc -l < SHA256SUMS)" \
    && apk --repositories-file /dev/null add --no-cache --no-network ./*.apk \
    && echo "7d658882e6aa7ec3fa10929546cf09352c30ca3611121d32427c62f768ec96ca  /inputs/headers/SHA256SUMS" | sha256sum -c - \
    && cd /inputs/headers \
    && test "$(find . -type f | wc -l)" -eq 40 \
    && test "$(find . -type l | wc -l)" -eq 0 \
    && sha256sum -c SHA256SUMS \
    && mkdir -p /out \
    && cc -std=c11 -Wall -Wextra -Werror -shared -fPIC -pthread \
       -I/inputs/headers/source/include -I/inputs/headers -I/src \
       /src/plugin.c /src/session_gate.c -lcrypto -o /out/session-gate.so \
    && readelf -h -d /out/session-gate.so > /out/elf.txt \
    && sha256sum /src/plugin.c /src/session_gate.c /src/session_gate.h > /out/source-sha256.txt \
    && cd /out && sha256sum session-gate.so > plugin.sha256 \
    && cc --version > /out/compiler.txt \
    && apk info -v | sort > /out/builder-apk-inventory.txt \
    && cp /inputs/inputs.json /out/build-inputs.json \
    && chmod 0555 /out/session-gate.so
USER mosquitto:mosquitto

FROM ghcr.io/jateeter/ei-mosquitto@sha256:9ed886a56cea251900e5e5b3b495a5127d98c6b592502b19a293a2c7d872da6f
ARG CI_REVISION=unrecorded
LABEL org.opencontainers.image.title="ei-mosquitto" \
      org.opencontainers.image.version="0.0.4" \
      org.opencontainers.image.source="https://github.com/jateeter/RealityEngine_CI" \
      org.opencontainers.image.revision=$CI_REVISION
COPY --from=session-gate-build /out/session-gate.so /usr/lib/mosquitto/session-gate.so
COPY --from=session-gate-build /out/ /usr/share/realityengine/session-gate/
# Runtime PKI/config must remain private and readable by the selected service UID.
USER mosquitto:mosquitto
# No embedded credentials or anonymous upstream listener. Mount reviewed TLS
# configuration explicitly, or the default broker startup fails closed.
CMD ["mosquitto", "-c", "/etc/realityengine/mosquitto.conf"]
