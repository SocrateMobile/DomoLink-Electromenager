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
from .miele import MieleAdapter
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
    "BaseApplianceAdapter",
    "ConnectLifeAdapter",
    "CookidooAdapter",
    "DreameAdapter",
    "MovaAdapter",
    "DysonAdapter",
    "EcovacsAdapter",
    "ElectroluxAdapter",
    "EufyCleanAdapter",
    "HomeConnectAdapter",
    "HomeIdAdapter",
    "HomeWhizAdapter",
    "HonAdapter",
    "IRobotAdapter",
    "LgThinqAdapter",
    "LiebherrAdapter",
    "MieleAdapter",
    "NarwalAdapter",
    "RoborockAdapter",
    "SmartThingsAdapter",
    "WhirlpoolAdapter",
    "create_adapter",
]
