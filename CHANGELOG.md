# Changelog

## 1.0.7

### Breaking changes
- Only the supported models are added: Connect-1 (EB101, EB100, EB110),
  Connect-2 (AC100, AC110), Connect-2 Security (AC200, AC210), C-Evo (CE100,
  CE200), Elite (SA110), C-Pulsar (CP100, CP110) and C-Smart (SM100, SM110).
  Devices of other models (e.g. C-Wall) and their entities are removed, with
  one warning in the log.
- Entities follow the services enabled for each device in the cloud
  (`Configuration.e_services`): blind only with S3, light only with S9,
  tilt-and-turn switch only with S5. Entities of services a device does not
  have are removed.
- The light is on/off. Devices with colours (they report op 68) offer the 8
  colours of the app as effects (`effect: Verde`); `rgb_color` is no longer
  accepted. Update automations that set a colour.
- Pressure is shown in hPa (devices report Pa). Home Assistant may ask to fix
  the statistics unit of the pressure sensor once.
- The opening sensor shows "Cerrada" / "Abierta" instead of 0 / 1 (checked on
  a real AC110), so it no longer keeps numeric statistics.

### Fixed
- Commands to devices that confirm only when done (about 4 s) timed out and
  marked the device unavailable. Commands now wait up to 10 seconds; periodic
  reads still 4.
- A new command while the blind was moving (`{"ack": false}`) was reported as
  a changed home token. It is now an error shown to the user ("busy").
- The integration failed to load ("Unique id ... is already in use") after the
  old 1.0.5 had been installed over 1.0.6 or later: its duplicate sensors
  (entity ids ending in `_2`) are now removed, with one warning in the log, and
  the original sensors keep their entity ids.
- After a cloud refresh that reloaded the integration (for example a new home
  token), the removed entities kept checking every 3 minutes whether to ask
  the cloud again. They now stop when they are removed.

### Changed
- The blind shows its movement: after a command it is shown opening or closing
  and its position is read about every second until it stops (at most 90 s).
  Devices report the new position when the blind stops, so the bar moves at
  the end of the movement; a reversed or interrupted movement keeps being
  followed until the blind reaches its target or stays still for 25 s.
- If several commands are sent to the same entity while the device is busy,
  only the latest one is sent.
- Commands that fail raise an error in the UI or automation (not responding,
  busy, not supported).
- All sensors of a device are read with one request (op 62), falling back to
  single reads on devices that do not support it.
- Sensors are created from the enabled services (S1 opening, S2 temperature and
  humidity, S7 CO₂, VOC, IAQ and pressure). Other readings listed by the cloud
  are still created disabled.
- The device page shows the model, firmware and MAC address; a diagnostic
  sensor shows the IP.
- Device data is refreshed from the cloud every 6 hours and a few minutes
  after a device stops answering or rejects the home token (checked again
  every 3 minutes while it lasts, asking the cloud at most every 10 minutes), reloading the
  integration only if something relevant changed (IP, token, names, services,
  firmware).
- Changing the LED colour while it is on no longer sends "on" first.
- README: rename windows in the MySmartWindow app; Home Assistant follows.
- README: install through the Home Assistant Marketplace (2026.11 or newer)
  with "Add from link" or the My Home Assistant button; HACS custom
  repositories only for 2026.10 or older. Warns not to install the old
  `IoTFenster/MySmartWindow` catalog entry (1.0.5) and explains how to move
  from it keeping devices and entities.
- New sensors "Calidad del aire", "Nivel CO2" and "Nivel VOC" show the level
  texts of the MySmartWindow app (e.g. "Excelente", "Aire fresco", "Ideal")
  with the same thresholds; attributes give the app colour, the reading and,
  for IAQ, what it means and what to do. Readings the app shows as "sin
  datos" (777, or VOC 0) are shown as unknown.
- Sensors show the decimals of the app (humidity, CO₂, IAQ and pressure
  without decimals, temperature and VOC with one) and better icons.
- Brand images: the icon is now also shipped at 512 px, and the MySmartWindow
  logo is included for light and dark themes.
- README: pictures of the supported devices, as shown in the MySmartWindow app.

### Development
- 118 automated tests (98% coverage); the simulated device now answers op 62,
  busy replies and moving blinds, with real device ids.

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
