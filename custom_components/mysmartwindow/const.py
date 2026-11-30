"""Constants for the MySmartWindow integration."""

DOMAIN = "mysmartwindow"

# Cloud API (only used during setup to fetch buildings, rooms and windows).
CLOUD_API_URL = "https://www.mysmartwindow.com:33332/hope/v3/users/buildings"
CLOUD_TIMEOUT = 60  # seconds (setup)
STARTUP_CLOUD_TIMEOUT = 15  # seconds (refresh at every start)

# Local API: plain JSON over TCP to the device IP (documented port 443).
SOCKET_PORT = 443
# Kept short so that one request (connect + read) stays under the 10 s after
# which Home Assistant warns that an entity update is slow.
CONNECT_TIMEOUT = 4  # seconds
READ_TIMEOUT = 4  # seconds
READ_LIMIT = 1024  # bytes

# The devices (ESP32) cannot handle several connections at once: requests to
# the same IP are sent one after another, with a short pause in between.
REQUEST_GAP = 0.1  # seconds
# After a failed request, polling of that IP is skipped for this long, so that
# an offline device does not pile up a queue of requests. Commands are always
# sent.
OFFLINE_BACKOFF = 10  # seconds

POLLING_INTERVAL = 15  # seconds

PLATFORMS = ["cover", "sensor", "light", "switch"]

# Service codes reported by the cloud for each window.
SERVICE_OSCILO = "S5"  # tilt-and-turn window motor
SERVICE_LED = "S9"

# Operation codes (see MySmartWindow IOT API training pages).
COMMANDS = {
    "LED ON": {"op": 60},
    "LED OFF": {"op": 61},
    "LED STATE": {"op": 66},
    "LED COLOR SELECTION": {"op": 65},
    "LED COLOR STATE": {"op": 68},
    "WINDOW OPEN": {"op": 54},
    "WINDOW CLOSE": {"op": 53},
    "WINDOW STATE": {"op": 55},
    "WINDOW MICRO OPEN": {"op": 73},
    "WINDOW MICRO STATE": {"op": 74},
    "BLIND UP": {"op": 7},
    "BLIND DOWN": {"op": 8},
    "BLIND STOP": {"op": 9},
    "BLIND STATE": {"op": 6},
    "BLIND POSITION UNIT": {"op": 63},
    "TEMPERATURE": {"op": 4},
    "HUMEDITY": {"op": 5},
    "Co2": {"op": 58},
    "VOC": {"op": 59},
    "IAQ": {"op": 71},
    "BAROMETRO": {"op": 72},
    "OP_SENSORS": {"op": 62},
}

# Readings enabled (polled) as sensors. The cloud also lists operations that are
# already shown by other entities (6 blind position, 55 window state, 66/68 LED
# state and colour) and undocumented ones (74, 503, 505, 605-613, which real
# devices answer with an empty reply or an error). Those sensors are created
# disabled: they are not polled unless the user enables them.
SENSOR_OPS = (2, 4, 5, 58, 59, 71, 72)

# Blind position as reported/accepted by the device: 0 = open, 120 = closed.
BLIND_DEVICE_MAX = 120
