"""Constants for DomoLink Électroménager."""
from __future__ import annotations

DOMAIN = "domolink_electromenager"
NAME = "DomoLink Électroménager"
VERSION = "1.10.3"

PANEL_URL_PATH = "domolink-electromenager"
PANEL_TITLE = "Électroménager"
PANEL_ICON = "mdi:washing-machine"
PANEL_MODULE_URL = f"/{DOMAIN}_panel/domolink-electromenager-panel.js?v={VERSION}"

CONF_BRAND = "brand"
CONF_REGION = "region"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_TOKEN = "token"
CONF_TV_PROTOCOL = "tv_protocol"
CONF_TV_CERTFILE = "tv_certfile"
CONF_TV_KEYFILE = "tv_keyfile"
CONF_PAIRING_CODE = "pairing_code"
TV_PROTOCOL_ANDROID = "androidtv"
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
        "auth_hint": "Créez une application 'Device Flow' sur developer.home-connect.com, puis saisissez uniquement votre Client ID (laissez les jetons vides) : DomoLink ouvrira la connexion automatique sans script. (Optionnel : vous pouvez aussi coller un Token OAuth2 existant.)",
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
        "name": "Samsung SmartThings (Cloud — PAT 24 h)",
        "short": "Samsung",
        "color": "#1428a0",
        "auth": "oauth_token",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://account.smartthings.com/tokens",
        "auth_hint": "⚠️ Attention : les jetons personnels (PAT) SmartThings expirent après 24 heures, et un abonnement Samsung est requis pour un accès Cloud/OAuth durable. Pour un pilotage gratuit, illimité et 100 % local, utilisez plutôt « Samsung Local (LocalThings) ».",
    },
    "samsung_local": {
        "name": "Samsung Local (via LocalThings — 100 % local & gratuit)",
        "short": "Samsung Local",
        "color": "#1428a0",
        "auth": "ha_bridge",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://github.com/mbillow/localthings",
        "auth_hint": "100 % local et gratuit (sans cloud ni PAT 24 h) : reprend automatiquement vos appareils Samsung (lave-linge, sèche-linge, frigo, four…) configurés dans l'intégration Home Assistant LocalThings. Cliquez simplement sur Valider.",
    },
    "manual_power": {
        "name": "Appareil manuel (Capteur de puissance HA)",
        "short": "Manuel",
        "color": "#10b981",
        "auth": "manual_power",
        "supports_local": True,
        "group": "white_goods",
        "auth_url": "https://github.com/SocrateMobile/DomoLink-Electromenager",
        "auth_hint": "Ajoutez n'importe quel appareil non connecté (plaque à induction, vieux lave-linge, pompe, four…) en le reliant à un capteur de puissance (W) Home Assistant : DomoLink déduit automatiquement En marche / Arrêté / Terminé.",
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
    # --- Multimédia (TV, Vidéoprojecteurs, Amplis AV, Enceintes Hi-Fi) ---
    "onkyo": {
        "name": "Onkyo / Pioneer / Integra (eISCP)",
        "short": "Onkyo",
        "color": "#111827",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://onkyo.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de l'ampli Onkyo/Pioneer/Integra (eISCP port 60128, aucun compte ni clé API requis).",
    },
    "denon": {
        "name": "Denon / Marantz (AVR & HEOS)",
        "short": "Denon",
        "color": "#b91c1c",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.denon.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre ampli Denon/Marantz ou enceinte HEOS (aucun compte ni clé API requis).",
    },
    "sonos": {
        "name": "Sonos (UPnP local)",
        "short": "Sonos",
        "color": "#0f172a",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.sonos.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale d'une enceinte Sonos (UPnP port 1400, aucun compte ni clé API requis).",
    },
    "devialet": {
        "name": "Devialet (Phantom / Dione / Mania)",
        "short": "Devialet",
        "color": "#d97706",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.devialet.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre appareil Devialet (IP Control v1, aucun compte ni clé API requis).",
    },
    "yamaha": {
        "name": "Yamaha MusicCast (YXC)",
        "short": "Yamaha",
        "color": "#4f46e5",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.yamaha.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre ampli ou enceinte Yamaha MusicCast (aucun compte ni clé API requis).",
    },
    "pjlink": {
        "name": "Vidéoprojecteur PJLink (Epson / BenQ / Optoma / JVC / Sony)",
        "short": "PJLink",
        "color": "#7c3aed",
        "auth": "local_or_token",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://pjlink.jbmia.or.jp",
        "auth_hint": "Saisissez l'adresse IP locale du vidéoprojecteur (port TCP 4352) et le mot de passe PJLink dans Clé API uniquement s'il est activé.",
    },
    "lg_webos": {
        "name": "LG webOS TV",
        "short": "LG TV",
        "color": "#a50034",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.lg.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre TV LG webOS (appairage direct sur l'écran de la TV).",
    },
    "sony_bravia": {
        "name": "Sony Bravia TV",
        "short": "Sony Bravia",
        "color": "#1d4ed8",
        "auth": "local_or_token",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.sony.fr",
        "auth_hint": "Saisissez l'adresse IP locale de votre TV Sony Bravia et la clé pré-partagée (PSK) dans Clé API.",
    },
    "wiim": {
        "name": "WiiM Home / LinkPlay",
        "short": "WiiM",
        "color": "#0284c7",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.wiimhome.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre streamer WiiM / LinkPlay (aucun compte ni clé API requis).",
    },
    "bluos": {
        "name": "BluOS (Bluesound / NAD / Dali)",
        "short": "BluOS",
        "color": "#2563eb",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://bluos.io",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre lecteur BluOS (port 11000, aucun compte ni clé API requis).",
    },
    "kef": {
        "name": "KEF Connect (LS50WII / LS60 / LSX II)",
        "short": "KEF",
        "color": "#0f766e",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://eu.kef.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre enceinte KEF Wireless (aucun compte ni clé API requis).",
    },
    "focal_naim": {
        "name": "Focal & Naim (Uniti / Mu-so / Diva)",
        "short": "Focal & Naim",
        "color": "#dc2626",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.naimaudio.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre appareil Focal & Naim (port 15081, aucun compte ni clé API requis).",
    },
    "bose": {
        "name": "Bose (SoundTouch / Smart)",
        "short": "Bose",
        "color": "#334155",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.bose.fr",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre enceinte ou barre de son Bose (port 8090, aucun compte ni clé API requis).",
    },
    "bang_olufsen": {
        "name": "Bang & Olufsen (Beoplay / Beosound)",
        "short": "B&O",
        "color": "#78716c",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.bang-olufsen.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre appareil Bang & Olufsen (port 8080, aucun compte ni clé API requis).",
    },
    "philips_tv": {
        "name": "Philips Ambilight TV (JointSpace)",
        "short": "Philips TV",
        "color": "#0b5ed7",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.philips.fr",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre TV Philips Ambilight (port 1925, aucun compte ni clé API requis).",
    },
    "roku": {
        "name": "Roku TV & Streamer (ECP)",
        "short": "Roku",
        "color": "#6d28d9",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.roku.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre lecteur ou TV Roku (ECP port 8060, aucun compte ni clé API requis).",
    },
    "kodi": {
        "name": "Kodi Media Center (JSON-RPC)",
        "short": "Kodi",
        "color": "#0ea5e9",
        "auth": "local_or_credentials",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://kodi.tv",
        "auth_hint": "Saisissez l'adresse IP locale de Kodi (port 8080) + identifiants JSON-RPC si activés.",
    },
    "cambridge_audio": {
        "name": "Cambridge Audio (StreamMagic SMOIP)",
        "short": "Cambridge Audio",
        "color": "#0f172a",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.cambridgeaudio.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre lecteur Cambridge Audio StreamMagic (aucun compte ni clé API requis).",
    },
    "sennheiser": {
        "name": "Sennheiser AMBEO",
        "short": "Sennheiser",
        "color": "#0284c7",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.sennheiser-hearing.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre barre de son Sennheiser AMBEO (aucun compte ni clé API requis).",
    },
    "panasonic_tv": {
        "name": "Panasonic Viera TV (NRC)",
        "short": "Panasonic TV",
        "color": "#1e40af",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.panasonic.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre TV Panasonic Viera (port 55000, aucun compte ni clé API requis).",
    },
    "google_cast": {
        "name": "Google Cast / Google TV / Harman Kardon / Shield",
        "short": "Google Cast",
        "color": "#2563eb",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://home.google.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre Chromecast, Google TV, Nvidia Shield ou enceinte Harman Kardon / JBL Cast (aucun compte ni clé API requis).",
    },
    "spotify": {
        "name": "Spotify Connect",
        "short": "Spotify",
        "color": "#1db954",
        "auth": "oauth_token",
        "supports_local": False,
        "group": "multimedia",
        "auth_url": "https://developer.spotify.com",
        "auth_hint": "Saisissez votre jeton OAuth Spotify Web API pour piloter tous vos appareils Spotify Connect.",
    },
    "klipsch": {
        "name": "Klipsch Connect (The Fives / Sevens / Nines / Cinema)",
        "short": "Klipsch",
        "color": "#b45309",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.klipsch.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre enceinte ou barre de son Klipsch (API locale StreamUnlimited).",
    },
    "bowers_wilkins": {
        "name": "Bowers & Wilkins (Formation / Panorama)",
        "short": "B&W",
        "color": "#1f2937",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.bowerswilkins.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre enceinte Bowers & Wilkins Formation / Panorama.",
    },
    "hisense_tv": {
        "name": "Hisense VIDAA TV (RemoteNOW)",
        "short": "Hisense TV",
        "color": "#00a0af",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.hisense.fr",
        "auth_hint": "Saisissez uniquement l'adresse IP locale de votre TV Hisense VIDAA.",
    },
    "tcl_tv": {
        "name": "TCL Smart TV (Google TV / Android TV / Roku)",
        "short": "TCL TV",
        "color": "#dc2626",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.tcl.com",
        "auth_hint": "Allumez la TV, puis saisissez son adresse IP locale. Sur les modèles Google TV / Android TV, un code à 6 caractères s'affichera ensuite à l'écran.",
    },
    "heos": {
        "name": "HEOS Multiroom (Denon / Marantz / Polk)",
        "short": "HEOS",
        "color": "#1e3a8a",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.denon.com",
        "auth_hint": "Saisissez uniquement l'adresse IP locale d'un appareil HEOS (protocole CLI TCP port 1255, multiroom complet).",
    },
    "samsung_tizen": {
        "name": "Samsung TV Tizen (Local WebSocket)",
        "short": "Samsung TV",
        "color": "#1428a0",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.samsung.com",
        "auth_hint": "Saisissez l'IP locale de votre TV Samsung (port 8001/8002, contrôle 100 % local sans SmartThings Cloud).",
    },
    "apple_tv": {
        "name": "Apple TV / HomePod (AirPlay)",
        "short": "Apple TV",
        "color": "#111827",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.apple.com/apple-tv-4k/",
        "auth_hint": "Saisissez l'adresse IP locale de votre Apple TV ou HomePod (AirPlay local port 7000).",
    },
    "fire_tv": {
        "name": "Amazon Fire TV (DIAL / ADB)",
        "short": "Fire TV",
        "color": "#f97316",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.amazon.fr",
        "auth_hint": "Saisissez l'adresse IP locale de votre Amazon Fire TV Stick / Cube (DIAL 8008 / ADB 5555).",
    },
    "jbl": {
        "name": "JBL One (Bar / Authentics / Charge Wi-Fi)",
        "short": "JBL One",
        "color": "#ea580c",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.jbl.com",
        "auth_hint": "Saisissez l'adresse IP locale de votre enceinte ou barre de son JBL One.",
    },
    "harman_kardon": {
        "name": "Harman Kardon One / Citation",
        "short": "Harman Kardon",
        "color": "#334155",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.harmankardon.com",
        "auth_hint": "Saisissez l'adresse IP locale de votre enceinte Harman Kardon One / Citation.",
    },
    "marshall": {
        "name": "Marshall Wi-Fi (Stanmore / Acton / Woburn)",
        "short": "Marshall",
        "color": "#78350f",
        "auth": "local_only",
        "supports_local": True,
        "group": "multimedia",
        "auth_url": "https://www.marshall.com",
        "auth_hint": "Saisissez l'adresse IP locale de votre enceinte Marshall Wi-Fi.",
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
CMD_SET_VOLUME = "set_volume"
CMD_VOLUME_UP = "volume_up"
CMD_VOLUME_DOWN = "volume_down"
CMD_SET_MUTE = "set_mute"
CMD_SELECT_SOURCE = "select_source"
CMD_NEXT_TRACK = "next_track"
CMD_PREVIOUS_TRACK = "previous_track"
CMD_SET_NUMERIC = "set_numeric"
CMD_RECALL_PRESET = "recall_preset"
CMD_SEND_KEY = "send_key"
CMD_SET_SHUFFLE = "set_shuffle"
CMD_SET_REPEAT = "set_repeat"
CMD_SET_ZONE = "set_zone"
