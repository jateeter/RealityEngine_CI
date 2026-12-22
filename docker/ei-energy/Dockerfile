FROM python@sha256:08a4c22c92b79ec821a7ad49768480039ee5b7accac3955228e75366e30abc8e
ARG CI_REVISION
LABEL org.opencontainers.image.title="ei-energy" \
      org.opencontainers.image.version="0.0.4" \
      org.opencontainers.image.source="https://github.com/jateeter/RealityEngine_CI" \
      org.opencontainers.image.revision=$CI_REVISION
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EI_OPERATIONAL_MACHINES=/opt/ei-energy/machines
COPY chirpstack /usr/local/bin/chirpstack
COPY node /usr/local/bin/node
COPY libatomic.so.1 /usr/lib/aarch64-linux-gnu/libatomic.so.1
COPY payload/ /opt/ei-energy/
COPY ei-energy.py /usr/local/bin/ei-energy
USER 65532:65532
WORKDIR /tmp
ENTRYPOINT ["python3", "/usr/local/bin/ei-energy"]
CMD ["info"]
