DOMAIN = "ecoforest_ecoair_egw24"
MANUFACTURER = "Ecoforest"
MODEL = "ecoAIR (Easynet EGW24)"

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 30  # seconds
# One poll is seven sequential requests; below ~10 s the gateway (which also
# serves the Ecoforest cloud) starts answering with errors.
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 600

CONF_PROTOCOL = "protocol"
DEFAULT_PROTOCOL = "https"
DEFAULT_PORT = 8000
