FROM docker.io/library/eclipse-mosquitto@sha256:fa12172a051310efe5bcb7a6a11b77bd5faacb82cbacd7742aa758bf024fd8e4
USER root
RUN apk upgrade --no-cache && mkdir -p /usr/share/realityengine && apk info -v | sort > /usr/share/realityengine/apk-inventory.txt
# Runtime PKI/config must remain private and readable by the selected service UID.
USER mosquitto:mosquitto
