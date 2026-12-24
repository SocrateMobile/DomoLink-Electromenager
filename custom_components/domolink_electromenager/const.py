"""Constants for DomoLink Électroménager."""
from __future__ import annotations

DOMAIN = "domolink_electromenager"
NAME = "DomoLink Électroménager"
VERSION = "1.3.0"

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
        "auth_url": "https://developer.home-connect.com",
        "auth_hint": "Saisissez uniquement votre Client ID Home Connect (Device Flow) pour autoriser en 1 clic dans votre navigateur, OU collez directement un Token / Refresh Token OAuth2.",
    },
    "miele": {
        "name": "Miele",
        "short": "Miele",
        "color": "#a6192e",
        "auth": "oauth_credentials",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://www.miele.com/f/com/en/register_api.aspx",
        "auth_hint": "Activez un client 3rd Party sur le portail Miele pour obtenir Client ID + Client Secret, puis saisissez votre email et mot de passe Miele@home.",
    },
    "hon": {
        "name": "hOn (Haier / Candy / Hoover)",
        "short": "hOn",
        "color": "#0085ca",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
        "auth_url": "https://www.hon-smarthome.com",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application mobile hOn.",
    },
    "whirlpool": {
        "name": "Whirlpool (KitchenAid / Hotpoint / Maytag)",
        "short": "Whirlpool",
        "color": "#eeb111",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
        "auth_url": "https://www.whirlpool.fr",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application mobile Whirlpool / 6th Sense.",
    },
    "homewhiz": {
        "name": "HomeWhiz (Beko / Grundig)",
        "short": "HomeWhiz",
        "color": "#007bc0",
        "auth": "credentials",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://www.homewhiz.com",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application mobile HomeWhiz.",
    },
    "electrolux": {
        "name": "Electrolux / AEG / Zanussi",
        "short": "Electrolux",
        "color": "#011e41",
        "auth": "credentials",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://www.electrolux.fr",
        "auth_hint": "Utilisez vos identifiants de l'application Electrolux Life / OneApp (+ code OTP si 2FA activé).",
    },
    "connectlife": {
        "name": "ConnectLife (Hisense / Gorenje / ASKO)",
        "short": "ConnectLife",
        "color": "#00a0af",
        "auth": "credentials",
        "supports_local": False,
        "group": "white_goods",
        "auth_url": "https://www.connectlife.io",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application mobile ConnectLife.",
    },
    "smartthings": {
        "name": "Samsung SmartThings",
        "short": "Samsung",
        "color": "#1428a0",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://account.smartthings.com/tokens",
        "auth_hint": "Générez un Personal Access Token (PAT) sur account.smartthings.com/tokens avec les droits appareils.",
    },
    "lg_thinq": {
        "name": "LG ThinQ",
        "short": "LG ThinQ",
        "color": "#a50034",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://thinq.developer.lge.com",
        "auth_hint": "Générez un Personal Access Token (PAT) sur thinq.developer.lge.com (ou saisissez un token OAuth2 EMP).",
    },
    "liebherr": {
        "name": "Liebherr SmartDevice",
        "short": "Liebherr",
        "color": "#1b365d",
        "auth": "local_or_token",
        "supports_local": True,
        "group": "cooling_kitchen",
        "auth_url": "https://developer.liebherr.com/apis/smartdevice-homeapi/",
        "auth_hint": "Mode local recommandé : activez HomeAPI dans l'app Liebherr SmartDevice (Paramètres → HomeAPI) et saisissez l'IP locale + la clé API.",
    },
    "cookidoo": {
        "name": "Thermomix Cookidoo",
        "short": "Thermomix",
        "color": "#009a44",
        "auth": "credentials",
        "supports_local": False,
        "group": "cooling_kitchen",
        "auth_url": "https://cookidoo.fr",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de votre compte Cookidoo.",
    },
    "homeid": {
        "name": "Philips HomeID (Versuni)",
        "short": "Philips HomeID",
        "color": "#0b5ed7",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "cooling_kitchen",
        "auth_url": "https://www.home.id",
        "auth_hint": "Saisissez l'IP locale (Condor LAN) ou vos identifiants de l'application Philips HomeID.",
    },
    "dyson": {
        "name": "MyDyson",
        "short": "Dyson",
        "color": "#7f3f98",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "cooling_kitchen",
        "auth_url": "https://www.dyson.fr/my-dyson",
        "auth_hint": "Saisissez l'IP locale + clé locale MQTT (recommandé) ou vos identifiants MyDyson (+ code OTP si demandé).",
    },
    "dreame": {
        "name": "Dreamehome",
        "short": "Dreame",
        "color": "#c9a050",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
        "auth_url": "https://www.dreametech.com",
        "auth_hint": "Utilisez vos identifiants de l'application Dreamehome (région eu par défaut).",
    },
    "mova": {
        "name": "MOVA Home",
        "short": "MOVA",
        "color": "#0ea5e9",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
        "auth_url": "https://www.mova-tech.com",
        "auth_hint": "Utilisez vos identifiants de l'application MOVA Home (région eu par défaut).",
    },
    "roborock": {
        "name": "Roborock",
        "short": "Roborock",
        "color": "#e43d30",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
        "auth_url": "https://www.roborock.com",
        "auth_hint": "Utilisez vos identifiants de l'application Roborock (+ IP locale optionnelle pour le pilotage LAN).",
    },
    "irobot": {
        "name": "iRobot Home (Roomba / Braava)",
        "short": "iRobot",
        "color": "#6cc24a",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "robot_vacuum",
        "auth_url": "https://www.irobot.fr",
        "auth_hint": "Mode local : IP du Roomba + BLID/mot de passe local (port 8883), ou compte iRobot Cloud.",
    },
    "ecovacs": {
        "name": "ECOVACS HOME (Deebot / Winbot)",
        "short": "ECOVACS",
        "color": "#0072ce",
        "auth": "credentials",
        "supports_local": False,
        "group": "robot_vacuum",
        "auth_url": "https://www.ecovacs.com",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application ECOVACS HOME.",
    },
    "eufy_clean": {
        "name": "eufy Clean",
        "short": "eufy Clean",
        "color": "#00a9e0",
        "auth": "credentials",
        "supports_local": True,
        "group": "robot_vacuum",
        "auth_url": "https://www.eufy.com",
        "auth_hint": "Utilisez vos identifiants de l'application eufy Clean / eufyHome.",
    },
    "narwal": {
        "name": "Narwal",
        "short": "Narwal",
        "color": "#38b2ac",
        "auth": "credentials",
        "supports_local": False,
        "group": "robot_vacuum",
        "auth_url": "https://www.narwal.com",
        "auth_hint": "Utilisez vos identifiants (email + mot de passe) de l'application Narwal.",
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
