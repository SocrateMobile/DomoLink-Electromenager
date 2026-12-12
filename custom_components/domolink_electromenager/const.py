"""Constants for DomoLink Électroménager."""
from __future__ import annotations

DOMAIN = "domolink_electromenager"
NAME = "DomoLink Électroménager"
VERSION = "1.0.1"

PANEL_URL_PATH = "domolink-electromenager"
PANEL_TITLE = "Électroménager"
PANEL_ICON = "mdi:washing-machine"
PANEL_MODULE_URL = f"/{DOMAIN}_panel/domolink-electromenager-panel.js?v={VERSION}"

CONF_BRAND = "brand"
CONF_REGION = "region"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_TOKEN = "token"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_CLIENT_ID = "client_id"
CONF_CLIENT_SECRET = "client_secret"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_API_KEY = "api_key"
CONF_OTP_CODE = "otp_code"
CONF_DEVICE_ID = "device_id"
CONF_LOCAL_KEY = "local_key"
CONF_USE_LOCAL = "use_local"
CONF_POLL_INTERVAL = "poll_interval"
CONF_SHOW_SIDEBAR_PANEL = "show_sidebar_panel"
CONF_DEFAULT_GROUPING = "default_grouping"

DEFAULT_REGION = "eu"
DEFAULT_POLL_INTERVAL = 60
DEFAULT_SHOW_SIDEBAR_PANEL = True
DEFAULT_GROUPING = "category"

GROUPING_MODES = ("room", "category", "brand")

# Brand metadata: key -> (display_name, color, auth_type, supports_local, categories_hint)
BRANDS: dict[str, dict[str, object]] = {
    "home_connect": {
        "name": "Home Connect (Bosch / Siemens / Neff / Gaggenau)",
        "short": "Home Connect",
        "color": "#005691",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
    },
    "miele": {
        "name": "Miele",
        "short": "Miele",
        "color": "#a6192e",
        "auth": "oauth_credentials",
        "supports_local": True,
        "group": "white_goods",
    },
    "hon": {
        "name": "hOn (Haier / Candy / Hoover)",
        "short": "hOn",
        "color": "#0085ca",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
    },
    "whirlpool": {
        "name": "Whirlpool (KitchenAid / Hotpoint / Maytag)",
        "short": "Whirlpool",
        "color": "#eeb111",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
    },
    "homewhiz": {
        "name": "HomeWhiz (Beko / Grundig)",
        "short": "HomeWhiz",
        "color": "#007bc0",
        "auth": "credentials",
        "supports_local": True,
        "group": "white_goods",
    },
    "electrolux": {
        "name": "Electrolux / AEG / Zanussi",
        "short": "Electrolux",
        "color": "#011e41",
        "auth": "credentials",
        "supports_local": True,
        "group": "white_goods",
    },
    "connectlife": {
        "name": "ConnectLife (Hisense / Gorenje / ASKO)",
        "short": "ConnectLife",
        "color": "#00a0af",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
    },
    "smartthings": {
        "name": "Samsung SmartThings",
        "short": "Samsung",
        "color": "#1428a0",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
    },
    "lg_thinq": {
        "name": "LG ThinQ",
        "short": "LG ThinQ",
        "color": "#a50034",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
    },
    "liebherr": {
        "name": "Liebherr SmartDevice",
        "short": "Liebherr",
        "color": "#1b365d",
        "auth": "local_or_token",
        "supports_local": True,
        "group": "cooling_kitchen",
    },
    "cookidoo": {
        "name": "Thermomix Cookidoo",
        "short": "Thermomix",
        "color": "#009a44",
        "auth": "credentials",
        "supports_local": False,
        "group": "cooling_kitchen",
    },
    "homeid": {
        "name": "Philips HomeID (Versuni)",
        "short": "Philips HomeID",
        "color": "#0b5ed7",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "cooling_kitchen",
    },
    "dyson": {
        "name": "MyDyson",
        "short": "Dyson",
        "color": "#7f3f98",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "cooling_kitchen",
    },
    "dreame": {
        "name": "Dreamehome",
        "short": "Dreame",
        "color": "#c9a050",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
    },
    "roborock": {
        "name": "Roborock",
        "short": "Roborock",
        "color": "#e43d30",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
    },
    "irobot": {
        "name": "iRobot Home (Roomba / Braava)",
        "short": "iRobot",
        "color": "#6cc24a",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "robot_vacuum",
    },
    "ecovacs": {
        "name": "ECOVACS HOME (Deebot / Winbot)",
        "short": "ECOVACS",
        "color": "#0072ce",
        "auth": "credentials",
        "supports_local": False,
        "group": "robot_vacuum",
    },
    "eufy_clean": {
        "name": "eufy Clean",
        "short": "eufy Clean",
        "color": "#00a9e0",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
    },
    "narwal": {
        "name": "Narwal",
        "short": "Narwal",
        "color": "#38b2ac",
        "auth": "credentials",
        "supports_local": False,
        "group": "robot_vacuum",
    },
}

# Standard normalized commands
CMD_START = "start"
CMD_PAUSE = "pause"
CMD_STOP = "stop"
CMD_POWER_ON = "power_on"
CMD_POWER_OFF = "power_off"
CMD_SET_PROGRAM = "set_program"
CMD_SET_OPTION = "set_option"
CMD_SET_TEMPERATURE = "set_temperature"
CMD_SET_DELAY_START = "set_delay_start"
CMD_SET_CHILD_LOCK = "set_child_lock"
CMD_DOCK_RETURN = "dock_return"
CMD_DOCK_EMPTY = "dock_empty"
CMD_DOCK_WASH_MOP = "dock_wash_mop"
CMD_DOCK_DRY_MOP = "dock_dry_mop"
CMD_RESET_CONSUMABLE = "reset_consumable"
