# Changelog

## 1.0.6

### Fixed
- The tilt-and-turn window state was never read from the device.
- Integration stopped working after a device IP or the home token changed
  (reported in issues #1 and #2 of the original IoTFenster/MySmartWindow repository): device data is now refreshed from the cloud
  at every start, falling back to the saved data if the cloud is unreachable.
- Blind position showed a wrong value right after setting it.
- Sensors crashed on connection errors.
- Devices no longer appear duplicated; empty devices left by older versions
  are removed automatically.
- Devices were overloaded: every entity opened its own connection at the same
  time and many requests timed out, so entities kept switching between
  available and unavailable. Requests to the same device are now sent one at
  a time, and polling of a device that stopped answering pauses for 10
  seconds (commands are still sent).
- The LED light kept switching between available and unavailable on devices
  that answer the colour read with an empty reply while the LED is on. The
  light now keeps its last known colour. An empty reply to a sensor read is
  logged once as "answered without data" instead of "not responding".
- An error reply from the device (`{"error": ..., "ack": false}`) was reported
  as a changed home token. It is now logged as an operation error.

### Changed
- Entities become unavailable when the device stops answering or rejects the
  request, with a single log message (no more errors every 15 seconds).
- Device requests time out after 4 seconds to connect and 4 seconds to read.
- Only documented readings are polled as sensors by default: opening (2),
  temperature (4), humidity (5), CO₂ (58), VOC (59), IAQ (71) and pressure
  (72). Sensors of readings already shown by other entities (blind position 6,
  window state 55, LED state 66 and colour 68) and of undocumented operations
  (74, 503, 505, 605-613) are now disabled: nothing is deleted, they keep
  their entity id and history, and they can be enabled again in the entity
  settings (they stay enabled after that).
- Temperature, humidity and CO₂ sensors have units and device classes, so
  Home Assistant keeps their history and statistics. Sensor names are now
  descriptive (e.g. "Temperatura" instead of "Sensor 4").
- Turning the LED on always sends the command, even if Home Assistant thinks
  it is already on.
- Setup screen translated (English, Spanish) with clearer error messages.
- Both the flat and the documented nested (`Room`/`Window`) cloud formats are
  supported.
- Sensor unique ids no longer depend on the device IP (migrated automatically;
  entity ids and automations are kept).
- Brand icon moved to `brand/` (Home Assistant 2026.3+).
- No longer uses the deprecated `CONCENTRATION_PARTS_PER_MILLION` constant
  (removed in Home Assistant 2027.8).

### Security
- The home token is no longer written to the logs.

### Development
- 65 automated tests (99% coverage) with a simulated device, run on every
  push; tested on Home Assistant 2025.1 and 2026.10.
- HACS validation now checks the correct category.
