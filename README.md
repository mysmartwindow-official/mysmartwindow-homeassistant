# MySmartWindow for Home Assistant

Control MySmartWindow devices (blinds, tilt-and-turn windows, LEDs and
environmental sensors) from Home Assistant. After setup the integration talks
to the devices **locally**; the cloud is only used to get the list of devices
and their credentials.

*[Versión en español más abajo.](#español)*

## Supported devices

| | Family | Models |
|---|---|---|
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/connect-1.png" width="72" alt="Connect-1"> | Connect-1 | EB101, EB100, EB110 |
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/connect-2.png" width="72" alt="Connect-2"> | Connect-2 | AC100, AC110 |
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/connect-2-security.png" width="72" alt="Connect-2 Security"> | Connect-2 Security | AC200, AC210 |
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/c-evo.png" width="72" alt="C-Evo"> | C-Evo | CE100, CE200 |
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/elite.png" width="72" alt="Elite"> | Elite | SA110 |
| <img src="https://raw.githubusercontent.com/mysmartwindow-official/mysmartwindow-homeassistant/main/images/devices/c-pulsar.png" width="72" alt="C-Pulsar"> | C-Pulsar | CP100, CP110 |
| | C-Smart | SM100, SM110 |

The pictures are the ones the MySmartWindow app shows for each device.

The model is the first five characters of the device id (e.g. `AC110…`).
Other devices of the account (for example C-Wall) are not added. What each
device offers depends on the services enabled for it in the MySmartWindow
cloud (see the table under Configuration).

## Requirements

- Home Assistant 2025.1 or newer.
- Home Assistant and the devices on the same local network (different subnets
  are fine if they can reach each other on TCP port 443).
- A MySmartWindow access token (see below).

## Installation

**HACS (recommended):** in HACS open ⋮ → **Custom repositories**, add
`https://github.com/mysmartwindow-official/mysmartwindow-homeassistant` with
category **Integration**, download **MySmartWindow** and restart Home
Assistant.

> Searching HACS for "MySmartWindow" without adding the custom repository
> still finds the old `IoTFenster/MySmartWindow` repository, which is no
> longer maintained. This step will not be needed once HACS lists this
> repository.

**Manual:** copy `custom_components/mysmartwindow` into the
`custom_components` folder of your Home Assistant configuration and restart.

## Configuration

1. Get an access token following the
   [MySmartWindow developer guide](https://www.mysmartwindow.es/training/get-start.html):
   in the MySmartWindow app, the home's main user opens **Integración** and
   presses **Generar** to get a validation code, which is exchanged for the
   access token.
2. In Home Assistant go to **Settings → Devices & services → Add integration**,
   search for **MySmartWindow** and paste the access token.

Each window appears as one device with its entities:

| Entity | When | Notes |
|---|---|---|
| Cover | blind motor (S3) | open, close, stop; position and opening/closing state with telemetry (S13) |
| Switch | tilt-and-turn motor (S5) | on = open, off = close |
| Light | LED (S9) | on/off; the 8 colours of the app as effects on devices that have them |
| Sensors | opening (S1), temperature and humidity (S2), CO₂, VOC, IAQ and pressure (S7) | read together every 15 s |
| Air quality levels | with S7 | texts and thresholds of the app ("Excelente", "Aire fresco"…) |
| IP | every device | diagnostic |

The device page shows the model, firmware and MAC address.

**Names:** devices and entities take the room and window names from the
MySmartWindow app. To rename a window, change it in the app: Home Assistant
picks up the new name by itself. A name changed in Home Assistant is kept as
it is and no longer follows the app.

Device IPs and credentials are refreshed from the cloud every time Home
Assistant starts or the integration is reloaded, every 6 hours, and a few
minutes after a device stops answering, so IP changes and new devices are
picked up automatically.

## Moving from the old repository

This is the maintained continuation of `IoTFenster/MySmartWindow`, which is no
longer maintained. The integration keeps the same internal name
(`mysmartwindow`), so your configuration, entities and automations are kept:

1. In HACS, remove the old **MySmartWindow** repository (do not delete the
   integration from Settings → Devices & services).
2. Add this repository (HACS → ⋮ → Custom repositories → category
   Integration), download it and restart Home Assistant.

## Troubleshooting

- **Entities are "unavailable"**: the device is not answering. Check that it is
  powered and on the same network as Home Assistant.
- **"is busy" when moving a blind**: the device refuses a new position while
  the blind is still moving. Wait until it stops or press stop first.
- **Log says "the home token may have changed"**: reload the integration
  (Settings → Devices & services → MySmartWindow → ⋮ → Reload). If it persists,
  remove the integration and add it again with a new access token.
- **Debug logs**: add to `configuration.yaml` and restart:
  ```yaml
  logger:
    logs:
      custom_components.mysmartwindow: debug
  ```
  Credentials are never written to the logs.

## Removal

Settings → Devices & services → MySmartWindow → ⋮ → **Delete**. If installed
with HACS, also remove it from HACS and restart Home Assistant.

## Development

```bash
pip install -r requirements_test.txt
ruff check custom_components tests
pytest
```

The tests use a simulated device that implements the documented local API
(`tests/simulator.py`). See [CHANGELOG.md](CHANGELOG.md) for changes.

---

## Español

Integración para controlar dispositivos MySmartWindow (persianas, ventanas
oscilobatientes, LED y sensores ambientales) desde Home Assistant. Tras el alta,
la comunicación con los dispositivos es **local**; la nube solo se usa para
obtener la lista de dispositivos y sus credenciales.

**Dispositivos compatibles:** Connect-1 (EB101, EB100, EB110), Connect-2
(AC100, AC110), Connect-2 Security (AC200, AC210), C-Evo (CE100, CE200), Elite
(SA110), C-Pulsar (CP100, CP110) y C-Smart (SM100, SM110). Los demás (por
ejemplo C-Wall) no se añaden. La tabla de arriba muestra la imagen de cada
uno en la app.

**Instalación:** en HACS abre ⋮ → **Repositorios personalizados**, añade
`https://github.com/mysmartwindow-official/mysmartwindow-homeassistant` con la
categoría **Integración**, descarga **MySmartWindow** y reinicia Home
Assistant. Si buscas "MySmartWindow" en HACS sin añadir el repositorio
personalizado, aparece el repositorio antiguo `IoTFenster/MySmartWindow`, que
ya no se mantiene. Este paso dejará de hacer falta cuando HACS incluya este
repositorio.

**Configuración:** obtén un token de acceso siguiendo la
[guía para desarrolladores](https://www.mysmartwindow.es/training/get-start.html)
(en la app, el usuario principal de la casa abre **Integración** y pulsa
**Generar**). Después, en Home Assistant: **Ajustes → Dispositivos y servicios →
Añadir integración → MySmartWindow** y pega el token.

**Nombres:** los dispositivos usan los nombres de habitación y ventana de la
app MySmartWindow. Para cambiar el nombre de una ventana, cámbialo en la app:
Home Assistant lo actualizará solo. Si lo cambias en Home Assistant, ese nombre
se queda fijo y deja de seguir a la app.

**Problemas frecuentes:** si las entidades aparecen como "no disponible", el
dispositivo no responde: comprueba que está encendido y en la misma red. Si el
registro indica que el token de la casa puede haber cambiado, recarga la
integración y, si persiste, elimínala y vuelve a añadirla con un token nuevo.

**Desinstalación:** Ajustes → Dispositivos y servicios → MySmartWindow → ⋮ →
**Eliminar**, y quítala también de HACS.
