# WLED Audio Sync Bridge (add-on v0.2.1)

AirPlay (Shairport Sync / AirPlay 2 for Home Assistant) → PulseAudio monitor →
WLED Audio Sync v2 multicast, plus artwork palette, genre intensity, and
Home Assistant now-playing sensors.

**Do not install until you say yes.** This folder is files only. Nothing here
has been installed on the Pi, Home Assistant, the Gledopto, or any other add-on.

## What it does

1. Reads a PulseAudio monitor (`parec` s16le 44.1 kHz mono) from the AirPlay
   stream and multicasts **WLED Audio Sync v2** packets to `239.0.0.1:11988`
   (44 bytes, header `00002`).
2. On each new AirPlay session (`active_start`), picks one calm effect at random
   among Midnoise (135), Plasmoid (133), Puddles (134), Noisemeter (136),
   Gravcenter (156). **First run defaults to Puddles** (flag persisted in
   `/data`). The choice is remembered for that session (not re-rolled per track).
3. Subscribes to Shairport Sync MQTT metadata (title, artist, album, genre/`asgn`,
   cover). Exposes HA sensors via the Supervisor API (`homeassistant_api`):
   - `sensor.airplay_now_playing_title`
   - `sensor.airplay_now_playing_artist`
   - `sensor.airplay_now_playing_album`
   - `sensor.airplay_now_playing_genre`
   - `sensor.airplay_now_playing_artwork`
4. When a track’s metadata lands, samples dominant colors from album artwork
   (Pillow quantize) and pushes them as segment `col` with **palette 5**
   (primary+secondary+tertiary built from segment colors). No `/paletteN.json`
   upload to the Gledopto.
5. Maps genre text to segment intensity `ix` (contrast dial for the calm effects).

### Genre → intensity buckets

| Bucket | `ix` | Genres (case-insensitive substring) |
|--------|------|--------------------------------------|
| low    | 80   | ambient, classical, jazz, acoustic, soundtrack, chill, downtempo, new age, lo-fi, lofi |
| mid    | 140  | pop, indie, folk, soul, r&b, rnb, country, reggae, blues |
| high   | 210  | rock, metal, electronic, dance, hip-hop, hip hop, punk, edm, techno, trap |
| unknown/empty | 128 | anything else |

### Palette choice (documented)

WLED 0.15 `color_from_palette`: palette `0` returns the segment’s own color for
that slot. Palettes `2..5` are built from segment colors. Effects such as
Puddles call `color_from_palette(..., 0)`. Setting `col` to three dominant RGB
triples and `pal: 5` maps artwork colors without uploading custom palette files.


## Party mode behavior (v0.2.1)

- Add-on **boot: manual** — not running by default.
- **Calling party** = start/restart this add-on, or re-arm while it is already up:
  - HTTP: `GET/POST http://<ha-host>:8199/party/start` (also `/party/stop`, `/party/status`)
  - MQTT: publish `ON` / `OFF` to `airplay2/bridge/party/set`
  - New AirPlay `active_start` also re-arms party
- While party is **inactive**, audio-sync packets are **not** sent (even if `dry_run: false`).
- On call, the bridge remembers the WLED effect in use (or sets a calm effect when `apply_wled_controls: true`).
- If you later change the WLED effect yourself, party clears and **stops sending**. It does **not** change your chosen effect back.
- Call party again to resume.
- `dry_run: true` still means no multicast on the wire. Party-active only gates sending; it does not bypass dry-run.

## Safe defaults

- `dry_run: true` — logs packets, does **not** multicast.
- `apply_wled_controls: false` — does **not** POST `/json/state` for fx/pal/ix/col
  until you turn it on.
- Does **not** change Gledopto AudioReactive receive mode (2) or port (11988).
- Does **not** enable MQTT on the existing AirPlay 2 add-on.

## Prerequisites (not changed by this add-on)

| Item | Expected state |
|------|----------------|
| Gledopto GL-C-016WL-D | WLED 0.15.4 @ `192.168.0.142`, AudioReactive receive mode **2**, sync port **11988** |
| AirPlay 2 add-on (`f5833945_airplay2`) | MQTT `enabled: "no"`, `mqtt_publish_cover: "no"` today — **you** must enable later for metadata/artwork/genre/session hooks |
| PulseAudio | Often only Dummy Output (`auto_null.monitor`) on this Pi; `source: auto` prefers a shairport-named monitor when present |
| Mosquitto / HA MQTT integration | Optional. Now-playing entities use Supervisor HA API; MQTT is `mqtt:want` only |

## Install later (only after you say yes)

1. Copy this `addon-v2/` folder to the Pi as `/addons/wled_audio_sync_bridge/`.
2. Home Assistant → Settings → Add-ons → Add-on Store → ⋮ → Check for updates /
   Local add-ons. Reload if needed.
3. Install **WLED Audio Sync Bridge** `0.2.1`. Keep `dry_run: true` and
   `apply_wled_controls: false` for the first start.
4. When ready to light the strip: set `dry_run: false`, then
   `apply_wled_controls: true`.
5. When ready for now-playing / palette / genre / session effect: enable MQTT
   (and cover publish) on the **AirPlay 2** add-on yourself; set `mqtt_topic`
   to match (default `airplay2`).

## Options

| Option | Default | Notes |
|--------|---------|-------|
| `source` | `auto` | Pulse monitor name, `auto`, or use CLI `simulate` for local tests |
| `multicast_address` | `239.0.0.1` | WLED sync multicast |
| `multicast_port` | `11988` | Must match Gledopto (do not change the device from here) |
| `gledopto_ip` | `192.168.0.142` | Label + HTTP target for fx/pal/ix/col |
| `dry_run` | `true` | No UDP multicast when true |
| `apply_wled_controls` | `false` | No `/json/state` posts when false |
| `mqtt_topic` | `airplay2` | Shairport parsed-metadata prefix |
| `mqtt_host` | `""` | Empty → use supervisor `mqtt:want` if available |

## Local dry-run on this computer

```bash
cd /workspace/wled-audio-sync-bridge/addon-v2
PYTHONPATH=. python3 -m bridge --source simulate --dry-run --seconds 1 --max-packets 5
```

## Layout

```
addon-v2/
  config.yaml  Dockerfile  build.yaml  run.sh
  README.md  TEST_CHECKLIST.md
  bridge/
    audio_sync.py        # packet builder + FFT + parec (gated by party)
    metadata_mqtt.py     # Shairport MQTT subscriber + party/set
    artwork_palette.py   # dominant colors → pal 5
    genre_intensity.py   # asgn → ix
    effect_picker.py     # session effect (first = Puddles)
    party_mode.py        # party-active flag + effect watch
    party_control.py     # HTTP :8199 + HA sensor helpers
    ha_entities.py       # Supervisor API sensors
    wled_http.py         # /json/state client (GET + POST)
    main.py
  tests/
```
