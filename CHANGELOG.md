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

### Changed
- Entities become unavailable when the device stops answering or rejects the
  request, with a single log message (no more errors every 15 seconds).
- Every device request has a 10-second timeout.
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

### Security
- The home token is no longer written to the logs.

### Development
- 53 automated tests (99% coverage) with a simulated device, run on every
  push; tested on Home Assistant 2025.1 and 2026.10.
- HACS validation now checks the correct category.
