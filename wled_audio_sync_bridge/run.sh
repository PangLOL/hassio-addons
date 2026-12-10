#!/usr/bin/with-contenv bashio
set -e

SOURCE=$(bashio::config 'source')
MCAST=$(bashio::config 'multicast_address')
PORT=$(bashio::config 'multicast_port')
GLEDOPTO=$(bashio::config 'gledopto_ip')
DRY=$(bashio::config 'dry_run')
APPLY=$(bashio::config 'apply_wled_controls')
MQTT_TOPIC=$(bashio::config 'mqtt_topic')
MQTT_HOST=$(bashio::config 'mqtt_host')
MQTT_PORT=$(bashio::config 'mqtt_port')
MQTT_USER=$(bashio::config 'mqtt_username')
MQTT_PASS=$(bashio::config 'mqtt_password')
PARTY_PORT=$(bashio::config 'party_http_port')
PARTY_POLL=$(bashio::config 'party_poll_interval')

# Prefer explicit mqtt_host; else supervisor MQTT service discovery when mqtt:want is satisfied.
if [ -z "$MQTT_HOST" ] && bashio::services.available "mqtt"; then
  MQTT_HOST=$(bashio::services "mqtt" "host")
  MQTT_PORT=$(bashio::services "mqtt" "port")
  MQTT_USER=$(bashio::services "mqtt" "username")
  MQTT_PASS=$(bashio::services "mqtt" "password")
  bashio::log.info "Using supervisor MQTT service at ${MQTT_HOST}:${MQTT_PORT}"
fi

ARGS=(
  --source "$SOURCE"
  --multicast "$MCAST"
  --port "$PORT"
  --gledopto-ip "$GLEDOPTO"
  --mqtt-topic "$MQTT_TOPIC"
  --mqtt-host "$MQTT_HOST"
  --mqtt-port "$MQTT_PORT"
  --mqtt-username "$MQTT_USER"
  --mqtt-password "$MQTT_PASS"
  --state-path /data/effect_picker_state.json
  --party-http-port "$PARTY_PORT"
  --party-poll-interval "$PARTY_POLL"
)

if bashio::var.true "$DRY"; then
  ARGS+=(--dry-run)
else
  ARGS+=(--no-dry-run)
fi

if bashio::var.true "$APPLY"; then
  ARGS+=(--apply-wled-controls)
fi

export PYTHONPATH=/app
exec python3 -m bridge "${ARGS[@]}"
