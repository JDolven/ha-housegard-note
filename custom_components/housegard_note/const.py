"""Constants for Housegard Note."""

DOMAIN = "housegard_note"

CONF_UPSTREAM_HOST = "upstream_host"
CONF_UPSTREAM_PORT = "upstream_port"

DEFAULT_PORT = 8383
DEFAULT_UPSTREAM_HOST = "hub.hekreu.me"  # Hekr EU, from the hub's reportDevInfo
DEFAULT_UPSTREAM_PORT = 83

EVENT_MESSAGE = f"{DOMAIN}_message"

# cmdIds seen in traffic.
CMD_DEVICE_STATUS = 19  # hub -> cloud: status for one detector
CMD_TIME = 21  # cloud -> hub: time sync
CMD_SCENE_ITEM = 26  # hub -> cloud
CMD_SCENE_END = 27  # hub -> cloud
CMD_REQUEST_STATUS = 29  # cloud -> hub: ask for status of all detectors
CMD_SCENE_QUERY = 31  # cloud -> hub
KNOWN_CMDS = {
    CMD_DEVICE_STATUS,
    CMD_TIME,
    CMD_SCENE_ITEM,
    CMD_SCENE_END,
    CMD_REQUEST_STATUS,
    CMD_SCENE_QUERY,
}
KNOWN_ACTIONS = {"heartbeat", "devSend", "appSend", "devLogin", "reportDevInfo"}
