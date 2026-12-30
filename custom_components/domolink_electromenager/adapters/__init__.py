"""Adapter registry and factory for all 19 DomoLink Électroménager brands."""
from __future__ import annotations

from typing import Any

import aiohttp

from .base import BaseApplianceAdapter
from .connectlife import ConnectLifeAdapter
from .cookidoo import CookidooAdapter
from .dreame import DreameAdapter, MovaAdapter
from .dyson import DysonAdapter
from .ecovacs import EcovacsAdapter
from .electrolux import ElectroluxAdapter
from .eufy_clean import EufyCleanAdapter
from .home_connect import HomeConnectAdapter
from .homeid import HomeIdAdapter
from .homewhiz import HomeWhizAdapter
from .hon import HonAdapter
from .irobot import IRobotAdapter
from .lg_thinq import LgThinqAdapter
from .liebherr import LiebherrAdapter
from .localthings import LocalThingsAdapter
from .manual_power import ManualPowerAdapter
from .miele import MieleAdapter
from .multimedia import (
    DenonAdapter,
    DevialetAdapter,
    LgWebOsAdapter,
    OnkyoAdapter,
    PjlinkAdapter,
    SonosAdapter,
    SonyBraviaAdapter,
    YamahaAdapter,
)
from .multimedia_extended import (
    BangOlufsenAdapter,
    BluosAdapter,
    BoseAdapter,
    FocalNaimAdapter,
    KefAdapter,
    KodiAdapter,
    PhilipsTvAdapter,
    RokuAdapter,
    WiimAdapter,
)
from .multimedia_more import (
    AppleTvAdapter,
    BowersWilkinsAdapter,
    CambridgeAudioAdapter,
    FireTvAdapter,
    GoogleCastAdapter,
    HarmanKardonAdapter,
    HeosAdapter,
    HisenseTvAdapter,
    JblOneAdapter,
    KlipschAdapter,
    MarshallAdapter,
    PanasonicTvAdapter,
    SamsungTizenAdapter,
    SennheiserAdapter,
    SpotifyConnectAdapter,
    TclTvAdapter,
)
from .narwal import NarwalAdapter
from .roborock import RoborockAdapter
from .smartthings import SmartThingsAdapter
from .whirlpool import WhirlpoolAdapter

ADAPTER_REGISTRY: dict[str, type[BaseApplianceAdapter]] = {
    "home_connect": HomeConnectAdapter,
    "miele": MieleAdapter,
    "hon": HonAdapter,
    "whirlpool": WhirlpoolAdapter,
    "homewhiz": HomeWhizAdapter,
    "electrolux": ElectroluxAdapter,
    "connectlife": ConnectLifeAdapter,
    "smartthings": SmartThingsAdapter,
    "samsung_local": LocalThingsAdapter,
    "manual_power": ManualPowerAdapter,
    "lg_thinq": LgThinqAdapter,
    "liebherr": LiebherrAdapter,
    "cookidoo": CookidooAdapter,
    "homeid": HomeIdAdapter,
    "dyson": DysonAdapter,
    "dreame": DreameAdapter,
    "mova": MovaAdapter,
    "roborock": RoborockAdapter,
    "irobot": IRobotAdapter,
    "ecovacs": EcovacsAdapter,
    "eufy_clean": EufyCleanAdapter,
    "narwal": NarwalAdapter,
    # Multimedia adapters
    "onkyo": OnkyoAdapter,
    "denon": DenonAdapter,
    "sonos": SonosAdapter,
    "devialet": DevialetAdapter,
    "yamaha": YamahaAdapter,
    "pjlink": PjlinkAdapter,
    "lg_webos": LgWebOsAdapter,
    "sony_bravia": SonyBraviaAdapter,
    "wiim": WiimAdapter,
    "bluos": BluosAdapter,
    "kef": KefAdapter,
    "focal_naim": FocalNaimAdapter,
    "bose": BoseAdapter,
    "bang_olufsen": BangOlufsenAdapter,
    "philips_tv": PhilipsTvAdapter,
    "roku": RokuAdapter,
    "kodi": KodiAdapter,
    "cambridge_audio": CambridgeAudioAdapter,
    "sennheiser": SennheiserAdapter,
    "panasonic_tv": PanasonicTvAdapter,
    "google_cast": GoogleCastAdapter,
    "spotify": SpotifyConnectAdapter,
    "klipsch": KlipschAdapter,
    "bowers_wilkins": BowersWilkinsAdapter,
    "hisense_tv": HisenseTvAdapter,
    "tcl_tv": TclTvAdapter,
    "heos": HeosAdapter,
    "samsung_tizen": SamsungTizenAdapter,
    "apple_tv": AppleTvAdapter,
    "fire_tv": FireTvAdapter,
    "jbl": JblOneAdapter,
    "harman_kardon": HarmanKardonAdapter,
    "marshall": MarshallAdapter,
}


def create_adapter(
    brand_key: str,
    session: aiohttp.ClientSession,
    config: dict[str, Any],
    entry_id: str,
) -> BaseApplianceAdapter:
    """Instantiate the adapter corresponding to `brand_key`."""
    adapter_cls = ADAPTER_REGISTRY.get(brand_key)
    if adapter_cls is None:
        raise ValueError(f"Unsupported appliance brand: {brand_key}")
    return adapter_cls(session=session, config=config, entry_id=entry_id)


__all__ = [
    "ADAPTER_REGISTRY",
    "BangOlufsenAdapter",
    "BaseApplianceAdapter",
    "BluosAdapter",
    "BoseAdapter",
    "BowersWilkinsAdapter",
    "CambridgeAudioAdapter",
    "ConnectLifeAdapter",
    "CookidooAdapter",
    "DenonAdapter",
    "DevialetAdapter",
    "DreameAdapter",
    "MovaAdapter",
    "DysonAdapter",
    "EcovacsAdapter",
    "ElectroluxAdapter",
    "EufyCleanAdapter",
    "FocalNaimAdapter",
    "GoogleCastAdapter",
    "HisenseTvAdapter",
    "HomeConnectAdapter",
    "HomeIdAdapter",
    "HomeWhizAdapter",
    "HonAdapter",
    "IRobotAdapter",
    "KefAdapter",
    "KlipschAdapter",
    "KodiAdapter",
    "LgThinqAdapter",
    "LgWebOsAdapter",
    "LiebherrAdapter",
    "MieleAdapter",
    "NarwalAdapter",
    "OnkyoAdapter",
    "PanasonicTvAdapter",
    "PhilipsTvAdapter",
    "PjlinkAdapter",
    "RoborockAdapter",
    "RokuAdapter",
    "SennheiserAdapter",
    "SmartThingsAdapter",
    "SonosAdapter",
    "SonyBraviaAdapter",
    "SpotifyConnectAdapter",
    "TclTvAdapter",
    "WhirlpoolAdapter",
    "WiimAdapter",
    "YamahaAdapter",
    "create_adapter",
]
