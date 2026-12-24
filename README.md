# iAquaLink (TCX / 0.8.0)

Home Assistant custom override of the built-in **Jandy iAquaLink** integration, updated for [`iaqualink==0.8.0`](https://github.com/flz/iaqualink-py/releases/tag/v0.8.0) so a **Jandy AquaLink TCX** pool controller works on **Home Assistant Core 2026.12+**.

This repository exists because Home Assistant Core `2026.12.3` still ships the built-in `iaqualink` integration pinned to `iaqualink==0.7.0`. That library rejects TCX systems (`tcx is not a supported system type`). Upstream [`flz/iaqualink-py` v0.8.0](https://github.com/flz/iaqualink-py) (released 23 November 2026) adds TCX support over WebSocket with a REST fallback. The matching Home Assistant integration lives on [`flz/home-assistant` branch `iaqualink-master`](https://github.com/flz/home-assistant/tree/iaqualink-master) and is the foundation of `custom_components/iaqualink/` here.

Use this override on a TCX panel (including firmware 1.14) until Home Assistant Core ships the 0.8.0 integration.

## Why this override exists

| Piece | Built-in HA 2026.12.3 | This custom component |
| --- | --- | --- |
| Library | `iaqualink==0.7.0` | `iaqualink==0.8.0` |
| TCX (`device_type: tcx`) | Rejected as unsupported | Supported |
| System status | `system.online` | `SystemStatus` (`ONLINE`, `CONNECTED`, …) |
| Refresh API | `system.update()` | `system.refresh()` |
| Climate devices | `AqualinkThermostat` | `AqualinkClimate` |
| Extra platforms | binary sensor, climate, light, sensor, switch | Adds `fan`, `number`, `button`, `select`, `vacuum` |

`iaqualink` 0.8.0 also introduced `UnsupportedSystem` for unknown `device_type` values. The integration skips those systems with a warning and continues with any supported systems on the same account.

## Requirements

- Home Assistant Core **2026.12.0 or newer** (developed and tested against **2026.12.3**)
- A Jandy iAquaLink account that can already see the TCX panel in the iAquaLink app
- Administrator access, because Marketplace installs custom integrations

## Install with Marketplace

This repository is a Marketplace / HACS-compatible custom integration. It overrides the built-in `iaqualink` domain, so Home Assistant must be restarted after install.

1. Open **Settings → Marketplace**.
2. Accept the Marketplace warning if this is the first visit.
3. Connect GitHub if Marketplace asks. Custom repositories are read from GitHub.
4. In the upper-right corner, select **Add from link**.
5. Under **GitHub link**, enter:

   ```text
   https://github.com/chayelheinsen/ha-iaqualink-tcx
   ```

6. If Marketplace asks for a type, choose **Integration**, then select **Add**.
7. Open **iAquaLink (TCX / 0.8.0)** and install it.
8. Restart Home Assistant (**Settings → System → Restart**, or the restart action Marketplace offers). The restart is required because this component replaces the built-in `iaqualink` integration.

### Manual install (optional)

Copy `custom_components/iaqualink/` into your Home Assistant configuration directory so the path is:

```text
<config>/custom_components/iaqualink/
```

Then restart Home Assistant.

## Re-add iAquaLink and verify TCX entities

After the restart:

1. Go to **Settings → Devices & services**.
2. If an existing **Jandy iAquaLink** entry is present from the built-in integration, remove it. The 0.8.0 library and entity model changed, so a clean re-add is the reliable path.
3. Select **Add integration**, search for **Jandy iAquaLink**, and sign in with the same email and password used by the iAquaLink app.
4. Open the TCX device and confirm the expected entities appear. Names follow the labels reported by the panel (`fr` fields) when present.

Typical TCX entities:

| Equipment | Home Assistant entity | Notes |
| --- | --- | --- |
| Filter pump (`filt0`) | `switch` | On/off filtration |
| Variable-speed pump (`ecm0`) | `fan` | Speed percentage and named presets from `spdList` |
| VSP min / max / priming / freeze-protect speeds, priming duration | `number` | RPM or seconds, depending on the field |
| Water, air, and solar temperatures | `sensor` | Display units follow the panel (`tempSetting`) |
| Heater / body thermostat (`TspBdy0`) | `climate` | Heat / off plus target temperature |
| Water, solar, and freeze set points | `number` | Standalone set-point controls |
| Low-voltage heater enable and status | `switch` / `sensor` | When the panel reports `lvh1` |
| Aux relays | `switch` | Spa, cleaner, and other auxiliaries |
| Color lights on aux relays | `light` | Named color effects when `et` is a color light type |
| Feature circuits, JVA valves, Zigbee auxiliaries | `switch` | When those circuits exist on the panel |
| Chlorinator boost | `switch` | When `swc0` is present |

Exact entity IDs depend on the panel labels and Home Assistant’s entity naming. After setup, filter Devices & services by the iAquaLink integration and confirm the filter pump, variable-speed pump, temperatures, numbers, heater climate, and aux switches or lights you actually have wired.

## Seasonal pump schedules

`iaqualink` 0.8.0 does **not** expose a schedule API. Winter and summer filtration programs belong in Home Assistant automations that drive the pump entities this integration creates.

A typical pattern:

1. Use the **filter pump** switch for simple on/off windows.
2. Use the **variable-speed pump** fan entity when you need a named preset or a speed percentage (for example a lower winter RPM and a higher summer RPM).
3. Trigger on time of day, season, or a helper such as `input_select.pool_season`.
4. Keep freeze protection in mind: TCX can expose freeze-protect speeds and set points as `number` entities; leave those at safe values rather than encoding freeze logic only in a schedule.

Example automation sketch (replace entity IDs with the ones on your system):

```yaml
alias: Pool pump summer daytime
triggers:
  - trigger: time
    at: "08:00:00"
conditions:
  - condition: state
    entity_id: input_select.pool_season
    state: Summer
actions:
  - action: fan.turn_on
    target:
      entity_id: fan.variable_speed_pump
    data:
      preset_mode: High
```

Build the matching winter automation with a lower preset or percentage, and add turn-off automations for the overnight window you want.

## What this repository contains

```text
custom_components/iaqualink/   # Override of the built-in iaqualink domain
hacs.json                      # Marketplace / HACS metadata
tests/                         # Packaging and mocked TCX integration tests
```

The integration Python is kept aligned with `flz/home-assistant@iaqualink-master` so a future upstream bump stays a copy-and-repackage exercise. Packaging changes unique to this override are:

- `manifest.json` version `0.8.0-custom.3`, documentation, issue tracker, and requirements `iaqualink==0.8.0` plus `h2==4.4.1`
- `translations/en.json` with every `[%key:...%]` reference resolved, because custom components cannot use Home Assistant Core’s build-time key expansion

### Patches

`iaqualink==0.8.0` sends TCX writes as WebSocket `StateController` frames whose `payload` is the raw desired-state delta plus `clientToken`. The cloud expects `{"state": {"desired": <delta>}, "clientToken": ...}`. The library also treats a missing or error acknowledgement as a debug-only best-effort wait, so Home Assistant can return success while the controller never changes.

`custom_components/iaqualink/tcx_patch.py` is applied from `__init__.py` before setup. It wraps the TCX write payload and waits briefly for an optional cloud ack. Live TCX hardware often does not send an ack on the one-shot command socket; a timeout or clean disconnect after send is logged at debug level and treated as success so Home Assistant can refresh entity state. Explicit cloud error frames, malformed acks, and WebSocket connect/send failures still log and raise `AqualinkServiceException`. The patch is idempotent across config-entry reloads.

## Development

Home Assistant 2026.12 requires Python 3.14.2 or newer.

```bash
python3.14 -m venv .venv
source .venv/bin/activate
pip install homeassistant==2026.12.3
pip install -c .venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt -r requirements_test.txt
pytest
```

Tests cover manifest and `hacs.json` validity, resolved translations, integration setup, coordinator refresh, `SystemStatus` / `UnsupportedSystem` handling, TCX entity creation against mocked `iaqualink==0.8.0` objects, and the TCX write-frame patch (desired-state payload, optional missing ack, cloud error frames, malformed acks, and idempotent application).

## Attribution

- Library: [Florent Thoumie / `flz/iaqualink-py`](https://github.com/flz/iaqualink-py) (`v0.8.0`, BSD-3-Clause). TCX support, WebSocket transport, and the 0.8.0 device model come from that project.
- Home Assistant integration: [Florent Thoumie / `flz/home-assistant` `iaqualink-master`](https://github.com/flz/home-assistant/tree/iaqualink-master), itself derived from [Home Assistant Core](https://github.com/home-assistant/core) (Apache-2.0).
- This repository packages that work as a custom component for TCX users on Home Assistant 2026.12 until Core includes it.

This project is unofficial and is not affiliated with Jandy, Zodiac Pool Systems, Fluidra, or the Home Assistant project.

## License

The Home Assistant integration code is Apache-2.0, matching Home Assistant Core. See [LICENSE.md](LICENSE.md). The `iaqualink` Python library remains BSD-3-Clause as published by its authors.
