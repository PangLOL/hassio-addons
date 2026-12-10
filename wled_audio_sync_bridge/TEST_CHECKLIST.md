# Home test checklist (AirPlay → WLED bridge)

**Do not install / enable live multicast until you say yes.**
Defaults: `dry_run: true`, `apply_wled_controls: false`.

## Prerequisites (leave as-is unless you choose to change them)

- [ ] Gledopto already AudioReactive **receive mode 2**, sync port **11988**
      (this add-on must not change those).
- [ ] AirPlay 2 add-on MQTT is currently **off** (`enabled: "no"`,
      `mqtt_publish_cover: "no"`). Metadata, artwork palette, genre intensity,
      and session effect randomization need you to enable those later — this
      bridge will not flip them.
- [ ] Optional: Mosquitto / HA MQTT integration. Now-playing sensors use the
      Supervisor HA API (`homeassistant_api`); MQTT is best-effort.

## After install (when you approve)

1. Keep `dry_run: true` and `apply_wled_controls: false`. Start the add-on.
   Confirm log lines show `DRY`, `len=44`, `header=b'00002\x00'`.
2. Set `dry_run: false` when you want multicast. Set `apply_wled_controls: true`
   when you want effect / palette / intensity HTTP posts.
3. If you want metadata features, enable MQTT + cover publish on the AirPlay 2
   add-on yourself and match `mqtt_topic` (default `airplay2`).

## Live checks at home

1. **Start an AirPlay session** from Siri / Apple Music to the receiver
   (Hass.io / your Shairport target).
2. **Effect reacts** — first-ever run should use **Puddles**; later sessions
   pick randomly among Midnoise, Plasmoid, Puddles, Noisemeter, Gravcenter.
   Confirm the strip reacts to the music (volume-reactive).
3. **Palette follows artwork** — on a new track with cover art, dominant colors
   appear as segment colors with palette 5.
4. **Genre shifts contrast** — `ix` moves with genre buckets (low ~80 / mid ~140 /
   high ~210 / unknown 128).
5. **HA now-playing entities update** —
   `sensor.airplay_now_playing_title`, `_artist`, `_album`, `_genre`
   (and `_artwork` available/unavailable).

## Notes

- Pulse on this Pi may only expose Dummy Output (`auto_null.monitor`); `source: auto`
  prefers a shairport-named monitor when one appears.
- Packet level scaling targets sampleRaw in the tens–low hundreds (capped 255)
  so Puddles (`volumeRaw > 1`) can flash.

## Party mode (v0.2.1)

- [ ] Add-on remains boot=manual / not started until you call it.
- [ ] Start add-on (call): party becomes active; with dry_run true, logs DRY not SENT.
- [ ] Change WLED effect in the WLED UI while party is active: bridge logs effect_changed and stops sending; your new effect stays.
- [ ] Re-arm via http://<ha>:8199/party/start or MQTT `airplay2/bridge/party/set` ON, or restart add-on.
- [ ] Confirm preset 1 "Locked sector map" and boot preset 0 were not changed by the bridge.
