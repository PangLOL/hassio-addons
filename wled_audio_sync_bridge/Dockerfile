ARG BUILD_FROM
FROM $BUILD_FROM

# python3 + pulse (parec/pactl) + numpy/Pillow/paho via apk when available
RUN apk add --no-cache \
      python3 \
      py3-pip \
      py3-numpy \
      py3-pillow \
      py3-paho-mqtt \
      pulseaudio-utils \
    || (apk add --no-cache python3 py3-pip pulseaudio-utils \
        && pip3 install --break-system-packages numpy pillow paho-mqtt)

WORKDIR /app
COPY bridge/ /app/bridge/
COPY run.sh /run.sh
RUN chmod +x /run.sh

CMD [ "/run.sh" ]
