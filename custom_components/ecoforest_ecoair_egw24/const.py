DOMAIN = "ecoforest_ecoair_egw24"
MANUFACTURER = "Ecoforest"
MODEL = "ecoAIR (Easynet EGW24)"

# Polling intervals per section (see protocol.POLL_SECTIONS). The live
# interval keeps its historic option key so existing entries carry over.
CONF_SCAN_INTERVAL = "scan_interval"
CONF_INTERVAL_PREFIX = "interval_"
# Below ~10 s the gateway (which also serves the Ecoforest cloud) starts
# answering with errors.
MIN_SCAN_INTERVAL = 10
MAX_SCAN_INTERVAL = 600
MAX_SECTION_INTERVAL = 86400


def option_key(section: str) -> str:
    """Options key holding the interval of one polling section."""
    return CONF_SCAN_INTERVAL if section == "live" else CONF_INTERVAL_PREFIX + section


def intervals_from_options(options) -> dict[str, int]:
    """Interval per section from the entry options, defaults where unset."""
    from .protocol import DEFAULT_INTERVALS

    return {
        section: int(options.get(option_key(section), default))
        for section, default in DEFAULT_INTERVALS.items()
    }

CONF_PROTOCOL = "protocol"
DEFAULT_PROTOCOL = "https"
DEFAULT_PORT = 8000
