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

### Home Assistant 2026.11 or newer (recommended)

Home Assistant 2026.11 includes HACS as the **Marketplace**. This repository
is not in its catalog yet, so add it from its link. The quickest way is this
button: it opens the repository in your Home Assistant.

[![Open this repository in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mysmartwindow-official&repository=mysmartwindow-homeassistant&category=integration)

Or step by step:

1. Go to **Settings → Marketplace** and choose **Add from link**.
2. Paste this link in **GitHub link** and press **Add**:
   `https://github.com/mysmartwindow-official/mysmartwindow-homeassistant`
   The first time, Home Assistant asks you to connect a GitHub account (you
   sign in at github.com/login/device). It only reads public information.
3. Two **MySmartWindow** entries appear. Open the one described as "Home
   Assistant integration for MySmartWindow (IoTFenster) windows and blinds"
   and press **Install**.
4. Restart Home Assistant (**Restart Home Assistant** when it asks).

New versions then show up as updates in Home Assistant.

> **Do not install the other "MySmartWindow" entry.** It is the old
> `IoTFenster/MySmartWindow` repository, described as "Documentation about the
> devices available in the MySmartWindow APP". It stays at version 1.0.5 and
> is no longer maintained. Installing it replaces this integration with 1.0.5
> without any warning. Until this repository is in the catalog, searching the
> Marketplace for "MySmartWindow" only finds that old entry.

### Home Assistant 2026.10 or older

In HACS open ⋮ → **Custom repositories**, add
`https://github.com/mysmartwindow-official/mysmartwindow-homeassistant` with type
**Integration**, download **MySmartWindow** and restart Home Assistant.

### Manual

Copy `custom_components/mysmartwindow` into the `custom_components` folder of
your Home Assistant configuration and restart. You will not get update
notices; to get them, see
[Already have the old integration installed?](#already-have-the-old-integration-installed).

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

## Already have the old integration installed?

This is the maintained continuation of `IoTFenster/MySmartWindow`, which is no
longer maintained. The integration keeps the same internal name
(`mysmartwindow`), so your configuration, entities and automations are kept.

**Installed from HACS or the Marketplace:** installing this repository fails
with "The mysmartwindow directory belongs to IoTFenster/MySmartWindow."

> **Do not use the option Home Assistant offers to remove the old one.** It
> deletes the integration together with its devices and entities.

Instead:

1. Make a backup.
2. Move the folder `/config/custom_components/mysmartwindow` out of
   `custom_components` (for example to `/config/mysmartwindow-old`). Use
   Samba, SSH or a file editor.
3. Restart Home Assistant.
4. Install this repository as described above (**Add from link**) and
   restart again.

Your configuration and entities are kept.

**Copied by hand from GitHub:** add this repository with **Add from link** and
press **Install**. It replaces the folder and keeps your configuration, and
from then on you get update notices.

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

Settings → Devices & services → MySmartWindow → ⋮ → **Delete**. Then, if you
installed it with the Marketplace or HACS, uninstall it there and restart Home
Assistant (the Marketplace only lets you uninstall it once the integration has
been deleted).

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

**Instalación (Home Assistant 2026.11 o posterior, recomendada):** Home
Assistant incluye HACS como **Marketplace**. Este repositorio aún no está en
su catálogo, así que se añade desde su enlace. Lo más rápido es este botón:
abre el repositorio en tu Home Assistant.

[![Abrir este repositorio en tu Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mysmartwindow-official&repository=mysmartwindow-homeassistant&category=integration)

O paso a paso:

1. Ve a **Configuración → Marketplace** y elige **Añadir desde enlace**.
2. Pega este enlace en **Enlace de GitHub** y pulsa **Añadir**:
   `https://github.com/mysmartwindow-official/mysmartwindow-homeassistant`
   La primera vez, Home Assistant pide conectar una cuenta de GitHub (se
   inicia sesión en github.com/login/device). Solo lee información pública.
3. Aparecen dos entradas **MySmartWindow**. Abre la que se describe como
   "Home Assistant integration for MySmartWindow (IoTFenster) windows and
   blinds" y pulsa **Instalar**.
4. Reinicia Home Assistant (**Reiniciar Home Assistant** cuando lo pida).

Las versiones nuevas aparecen después como actualizaciones en Home Assistant.

> **No instales la otra entrada "MySmartWindow".** Es el repositorio antiguo
> `IoTFenster/MySmartWindow`, descrito como "Documentation about the devices
> available in the MySmartWindow APP". Se queda en la versión 1.0.5 y ya no se
> mantiene. Si lo instalas, sustituye esta integración por la 1.0.5 sin
> avisar. Mientras este repositorio no esté en el catálogo, si buscas
> "MySmartWindow" en el Marketplace solo aparece esa entrada antigua.

**HACS (Home Assistant 2026.10 o anterior):** en HACS abre ⋮ →
**Repositorios personalizados**, añade
`https://github.com/mysmartwindow-official/mysmartwindow-homeassistant` con el
tipo **Integración**, descarga **MySmartWindow** y reinicia Home Assistant.

**Instalación manual:** copia `custom_components/mysmartwindow` en la carpeta
`custom_components` de la configuración de Home Assistant y reinicia. Así no
recibes avisos de actualización; para recibirlos, mira el apartado siguiente.

**¿Ya tenías la integración antigua?** Esta es la continuación mantenida de
`IoTFenster/MySmartWindow`, que ya no se mantiene. La integración conserva el
mismo nombre interno (`mysmartwindow`), así que se conservan la configuración,
las entidades y las automatizaciones.

- **Instalada desde HACS o el Marketplace:** al instalar este repositorio
  aparece "El directorio mysmartwindow pertenece a IoTFenster/MySmartWindow."
  **No uses la opción que ofrece Home Assistant para eliminar la antigua:**
  borra la integración junto con sus dispositivos y entidades. En su lugar:
  1. Haz una copia de seguridad.
  2. Mueve la carpeta `/config/custom_components/mysmartwindow` fuera de
     `custom_components` (por ejemplo a `/config/mysmartwindow-old`). Usa
     Samba, SSH o un editor de archivos.
  3. Reinicia Home Assistant.
  4. Instala este repositorio como se indica arriba (**Añadir desde enlace**)
     y vuelve a reiniciar.

  Se conservan la configuración y las entidades.
- **Copiada a mano desde GitHub:** añade este repositorio con **Añadir desde
  enlace** y pulsa **Instalar**. Sustituye la carpeta, conserva la
  configuración y desde entonces recibes avisos de actualización.

**Configuración:** obtén un token de acceso siguiendo la
[guía para desarrolladores](https://www.mysmartwindow.es/training/get-start.html)
(en la app, el usuario principal de la casa abre **Integración** y pulsa
**Generar**). Después, en Home Assistant: **Configuración → Dispositivos y servicios →
Añadir integración → MySmartWindow** y pega el token.

**Nombres:** los dispositivos usan los nombres de habitación y ventana de la
app MySmartWindow. Para cambiar el nombre de una ventana, cámbialo en la app:
Home Assistant lo actualizará solo. Si lo cambias en Home Assistant, ese nombre
se queda fijo y deja de seguir a la app.

**Problemas frecuentes:** si las entidades aparecen como "no disponible", el
dispositivo no responde: comprueba que está encendido y en la misma red. Si el
registro indica que el token de la casa puede haber cambiado, recarga la
integración y, si persiste, elimínala y vuelve a añadirla con un token nuevo.

**Desinstalación:** Configuración → Dispositivos y servicios → MySmartWindow → ⋮
→ **Eliminar**. Después, si la instalaste con el Marketplace o con HACS,
desinstálala allí y reinicia Home Assistant.
