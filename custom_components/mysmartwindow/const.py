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
READ_TIMEOUT = 4  # seconds (periodic reads)
# Commands get longer: some devices only confirm once the action is done (the
# C-Wall LED answers after its ~4 s animation).
COMMAND_READ_TIMEOUT = 10  # seconds
READ_LIMIT = 1024  # bytes

# The devices (ESP32) cannot handle several connections at once: requests to
# the same IP are sent one after another, with a short pause in between.
REQUEST_GAP = 0.1  # seconds
# After a failed request, polling of that IP is skipped for this long, so that
# an offline device does not pile up a queue of requests. Commands are always
# sent.
OFFLINE_BACKOFF = 10  # seconds

POLLING_INTERVAL = 15  # seconds

# The device list (IPs, home token, services, firmware) is fetched again from
# the cloud every few hours, and sooner when a device stops answering for a
# few minutes (e.g. it got a new IP), at most once per CLOUD_REFRESH_MIN_GAP.
CLOUD_REFRESH_INTERVAL = 6 * 3600  # seconds
OFFLINE_REFRESH_DELAY = 180  # seconds
CLOUD_REFRESH_MIN_GAP = 600  # seconds

# After a blind command its position is read every TRACK_INTERVAL seconds so
# Home Assistant shows the blind moving. Devices only report a new position
# when a movement ends (or is interrupted), so after open/close/set position
# the blind is followed until it reaches the target, or its position has not
# changed for TRACK_IDLE seconds (stopped half-way, e.g. from the wall
# switch), or TRACK_MAX passes. After stop, until TRACK_STABLE_READS equal
# reads.
TRACK_INTERVAL = 1  # seconds
TRACK_STABLE_READS = 3
TRACK_IDLE = 25  # seconds
TRACK_MAX = 90  # seconds

# All sensors of a window are read with one OP_SENSORS request; its reply is
# shared by the sensors of that window for this long.
SENSORS_CACHE = 5  # seconds

PLATFORMS = ["cover", "sensor", "light", "switch"]

# Models supported by this integration (first 5 characters of Id_Window:
# family + model). Other devices (e.g. C-Wall) are not created.
SUPPORTED_MODELS: dict[str, str] = {
    "EB101": "Connect-1 Limitado",
    "EB100": "Connect-1",
    "EB110": "Connect-1 Plus",
    "AC100": "Connect-2",
    "AC110": "Connect-2 Plus",
    "AC200": "Connect-2 Security",
    "AC210": "Connect-2 Security+",
    "CE100": "C-Evo",
    "CE200": "C-Evo Security",
    "SA110": "Elite",
    "CP100": "C-Pulsar",
    "CP110": "C-Pulsar Plus",
    "SM100": "C-Smart",
    "SM110": "C-Smart Plus",
}

# Service codes reported by the cloud for each window (only the ones in the
# public API documentation are used).
SERVICE_OPENING = "S1"  # opening sensor (op 2)
SERVICE_CLIMATE = "S2"  # temperature and humidity (ops 4, 5)
SERVICE_BLIND = "S3"  # blind motor
SERVICE_OSCILO = "S5"  # tilt-and-turn window motor
SERVICE_AIR = "S7"  # CO2, VOC, IAQ, pressure (ops 58, 59, 71, 72)
SERVICE_LED = "S9"
SERVICE_BLIND_POSITION = "S13"  # blind position (ops 6, 63)

# Readings provided by each service.
SERVICE_SENSOR_OPS: dict[str, tuple[int, ...]] = {
    SERVICE_OPENING: (2,),
    SERVICE_CLIMATE: (4, 5),
    SERVICE_AIR: (58, 59, 71, 72),
}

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
