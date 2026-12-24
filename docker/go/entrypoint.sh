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
# Outbound, Go reaches its peers through tls_front.py --egress on loopback
# (RE_TLS_EGRESS; RealityEngine_GO#76). All three processes run under this
# shell; any one exiting stops the container.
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
# Outbound, Go reaches its peers through the egress relay on loopback, which
# opens the TLS at the profile with the instance's certificate
# (RealityEngine_GO#76).
egress=$((public + 20000))
python3 /app/front/scripts/lib/tls_front.py --egress --listen "127.0.0.1:$egress" &
egress_pid=$!
# Go must not start before the relay listens: the PE bootstraps its sources
# from its RE at boot, once, through the relay. Started together, the
# bootstrap's first call met a closed port, interned nothing and was not
# retried, so a containerized go-1 ran with no test sources (#968).
if ! python3 - "$egress" "$egress_pid" <<'PY'
import os, socket, sys, time
port, pid = int(sys.argv[1]), int(sys.argv[2])
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    try:
        os.kill(pid, 0)
    except OSError:
        sys.exit("entrypoint: the egress relay exited before it listened")
    try:
        socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
        sys.exit(0)
    except OSError:
        time.sleep(0.1)
sys.exit(f"entrypoint: the egress relay did not listen on 127.0.0.1:{port} within 30 s")
PY
then
    kill -TERM "$egress_pid" 2>/dev/null || true
    exit 1
fi
export "$var=$inner" RE_BIND_HOST=127.0.0.1 RE_TLS_EGRESS="127.0.0.1:$egress"
"$bin" &
go_pid=$!
python3 /app/front/scripts/lib/tls_front.py --listen "0.0.0.0:$public" --upstream "127.0.0.1:$inner" &
front_pid=$!

stop() { kill -TERM "$go_pid" "$front_pid" "$egress_pid" 2>/dev/null || true; }
trap stop TERM INT
status=0
wait -n "$go_pid" "$front_pid" "$egress_pid" || status=$?
stop
wait || true
exit "$status"
