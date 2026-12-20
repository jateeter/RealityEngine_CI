# API/connector candidate only. Build output remains on the hosted qualification runner.
FROM python@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
COPY chirpstack /usr/local/bin/chirpstack
# Runtime deployments must provision their private config/PKI for this UID.
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/chirpstack"]
