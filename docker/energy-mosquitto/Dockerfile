FROM docker.io/library/eclipse-mosquitto@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4
USER root
ARG BUSYBOX_MIN_VERSION=1.37.0-r35
ARG SQLITE_MIN_VERSION=3.54.1-r1
RUN apk upgrade --no-cache \
    && apk add --no-cache "busybox>=${BUSYBOX_MIN_VERSION}" "busybox-binsh>=${BUSYBOX_MIN_VERSION}" "ssl_client>=${BUSYBOX_MIN_VERSION}" "sqlite-libs>=${SQLITE_MIN_VERSION}" \
    && mkdir -p /usr/share/realityengine \
    && apk info -v | sort > /usr/share/realityengine/apk-inventory.txt
# Runtime PKI/config must remain private and readable by the selected service UID.
USER mosquitto:mosquitto
