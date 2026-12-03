#!/bin/bash
# The Go engine's container entrypoint (RealityEngine_CI#968): entrypoint.sh re|pe
#
# Off the lane (no RE_TLS_CERT), the Go listener binds every interface on the
# service port itself.
#
# On the lane, crypto/tls cannot restrict TLS 1.3 suites, so the Go listener
# stays on the container's loopback, one port up by 10000, and
# scripts/lib/tls_front.py serves the service port at the profile with mTLS and
# the CRL (RealityEngine_GO#6; TRANSPORT_SECURITY.md, Go services), as
# lib/follower-instance.sh does natively. RealityEngine_GO refuses a non-loopback
# RE_BIND_HOST with lane TLS on, so the listener cannot be exposed by mistake.
# Both processes run under this shell; either one exiting stops the container.
set -euo pipefail

case "${1:-}" in
    re) bin=/app/bin/reality-engine    var=REALITY_ENGINE_PORT ;;
    pe) bin=/app/bin/perception-engine var=PERCEPTION_ENGINE_PORT ;;
    *)  echo "usage: entrypoint.sh re|pe" >&2; exit 2 ;;
esac
public="${!var:?$var must be set}"

if [ -z "${RE_TLS_CERT:-}" ]; then
    export RE_BIND_HOST=0.0.0.0
    exec "$bin"
fi

inner=$((public + 10000))
export "$var=$inner" RE_BIND_HOST=127.0.0.1
"$bin" &
go_pid=$!
python3 /app/front/scripts/lib/tls_front.py --listen "0.0.0.0:$public" --upstream "127.0.0.1:$inner" &
front_pid=$!

stop() { kill -TERM "$go_pid" "$front_pid" 2>/dev/null || true; }
trap stop TERM INT
status=0
wait -n "$go_pid" "$front_pid" || status=$?
stop
wait || true
exit "$status"
