"""Local network auto-discovery (Zeroconf/mDNS & UDP) for DomoLink Électroménager."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
import socket
from typing import Any

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Mapping from mDNS service type -> (brand_key, default_port, friendly_label)
MDNS_SERVICE_BRAND_MAP: dict[str, tuple[str, int, str]] = {
    "_homeconnect._tcp.local.": ("home_connect", 443, "Home Connect (Bosch/Siemens/Neff)"),
    "_mieleathome._tcp.local.": ("miele", 80, "Miele@home"),
    "_dyson_mqtt._tcp.local.": ("dyson", 1883, "Dyson (MQTT local)"),
    "_liebherr._tcp.local.": ("liebherr", 8080, "Liebherr SmartDevice HomeAPI"),
    "_fb._tcp.local.": ("electrolux", 80, "Electrolux / AEG"),
    "_matter._tcp.local.": ("homewhiz", 5540, "Appareil Matter (HomeWhiz / SmartThings)"),
    # Multimedia mDNS services (verified from official APKs)
    "_sonos._tcp.local.": ("sonos", 1400, "Sonos (UPnP local)"),
    "_devialet-http._tcp.local.": ("devialet", 80, "Devialet (IP Control)"),
    "_heos-audio._tcp.local.": ("denon", 1255, "Denon / Marantz HEOS"),
    "_yamaha._tcp.local.": ("yamaha", 80, "Yamaha MusicCast"),
    "_linkplay._tcp.local.": ("wiim", 443, "WiiM / LinkPlay"),
    "_musc._tcp.local.": ("bluos", 11000, "BluOS (Bluesound / NAD)"),
    "_leo._tcp.local.": ("focal_naim", 15081, "Focal & Naim"),
    "_bose-passport._tcp.local.": ("bose", 8090, "Bose"),
    "_smoip._tcp.local.": ("cambridge_audio", 80, "Cambridge Audio StreamMagic"),
    "_sennheiser._tcp.local.": ("sennheiser", 80, "Sennheiser AMBEO"),
    "_googlecast._tcp.local.": ("google_cast", 8008, "Google Cast / Google TV"),
    "_androidtvremote2._tcp.local.": ("google_cast", 8008, "Android TV / Google TV / Shield"),
}


@dataclass(slots=True)
class DiscoveredAppliance:
    """Represents an appliance discovered on the local network."""

    brand: str
    host: str
    port: int
    name: str
    service_type: str
    serial: str | None = None

    @property
    def label(self) -> str:
        return f"{self.name} ({self.brand}) — {self.host}"


def infer_brand_from_zeroconf(service_type: str, name: str = "", properties: dict[str, Any] | None = None) -> str | None:
    """Infer brand_key from Zeroconf service type and TXT properties."""
    stype = service_type.lower()
    if stype in MDNS_SERVICE_BRAND_MAP:
        return MDNS_SERVICE_BRAND_MAP[stype][0]

    haystack = f"{stype} {name} {properties or ''}".lower()
    for token, brand in (
        ("homeconnect", "home_connect"),
        ("miele", "miele"),
        ("dyson", "dyson"),
        ("liebherr", "liebherr"),
        ("philips", "homeid"),
        ("condor", "homeid"),
        ("roborock", "roborock"),
        ("irobot", "irobot"),
        ("roomba", "irobot"),
        ("dreame", "dreame"),
        ("electrolux", "electrolux"),
        ("sonos", "sonos"),
        ("devialet", "devialet"),
        ("denon", "denon"),
        ("marantz", "denon"),
        ("heos", "denon"),
        ("onkyo", "onkyo"),
        ("pioneer", "onkyo"),
        ("integra", "onkyo"),
        ("yamaha", "yamaha"),
        ("musiccast", "yamaha"),
        ("webos", "lg_webos"),
        ("bravia", "sony_bravia"),
        ("pjlink", "pjlink"),
        ("wiim", "wiim"),
        ("linkplay", "wiim"),
        ("bluos", "bluos"),
        ("bluesound", "bluos"),
        ("kef", "kef"),
        ("naim", "focal_naim"),
        ("focal", "focal_naim"),
        ("bose", "bose"),
        ("beo", "bang_olufsen"),
        ("philips_tv", "philips_tv"),
        ("roku", "roku"),
        ("kodi", "kodi"),
        ("smoip", "cambridge_audio"),
        ("cambridge", "cambridge_audio"),
        ("sennheiser", "sennheiser"),
        ("ambeo", "sennheiser"),
        ("panasonic", "panasonic_tv"),
        ("viera", "panasonic_tv"),
        ("googlecast", "google_cast"),
        ("androidtv", "google_cast"),
        ("chromecast", "google_cast"),
    ):
        if token in haystack:
            return brand
    return None


async def _probe_irobot_udp(timeout: float = 1.2) -> list[DiscoveredAppliance]:
    """Send iRobot discovery UDP broadcast on port 5678 ('irobotmcs')."""
    found: list[DiscoveredAppliance] = []

    def _run_udp() -> list[DiscoveredAppliance]:
        results: list[DiscoveredAppliance] = []
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(timeout)
        try:
            sock.sendto(b"irobotmcs", ("255.255.255.255", 5678))
            while True:
                try:
                    data, addr = sock.recvfrom(4096)
                except (TimeoutError, OSError):
                    break
                try:
                    payload = json.loads(data.decode("utf-8", errors="ignore"))
                except ValueError:
                    continue
                if isinstance(payload, dict) and payload.get("hostname"):
                    blid = str(payload.get("hostname", "")).split("-")[-1]
                    results.append(
                        DiscoveredAppliance(
                            brand="irobot",
                            host=addr[0],
                            port=8883,
                            name=str(payload.get("robotname") or payload.get("hostname") or "iRobot"),
                            service_type="udp:5678",
                            serial=blid or None,
                        )
                    )
        except OSError:
            pass
        finally:
            sock.close()
        return results

    try:
        found = await asyncio.to_thread(_run_udp)
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.debug("iRobot UDP probe error: %s", err)
    return found


async def _browse_mdns(hass: HomeAssistant, timeout: float = 2.0) -> list[DiscoveredAppliance]:
    """Browse mDNS services via Home Assistant Zeroconf if available."""
    found: list[DiscoveredAppliance] = []
    try:
        from homeassistant.components import zeroconf as ha_zeroconf
        from zeroconf import ServiceBrowser, ServiceListener

        zc = await ha_zeroconf.async_get_instance(hass)
    except Exception as err:
        _LOGGER.debug("Zeroconf unavailable for active scan: %s", err)
        return found

    seen: set[tuple[str, str]] = set()

    class _Listener(ServiceListener):
        def add_service(self, zc_inst: Any, type_: str, name: str) -> None:
            info = zc_inst.get_service_info(type_, name, timeout=500)
            if not info:
                return
            addrs = info.parsed_addresses() if hasattr(info, "parsed_addresses") else []
            if not addrs:
                return
            host = addrs[0]
            brand = infer_brand_from_zeroconf(type_, name, getattr(info, "properties", None))
            if not brand:
                return
            key = (brand, host)
            if key in seen:
                return
            seen.add(key)
            found.append(
                DiscoveredAppliance(
                    brand=brand,
                    host=host,
                    port=info.port or MDNS_SERVICE_BRAND_MAP.get(type_, ("", 80, ""))[1],
                    name=name.split(".")[0],
                    service_type=type_,
                )
            )

        def remove_service(self, zc_inst: Any, type_: str, name: str) -> None:
            return None

        def update_service(self, zc_inst: Any, type_: str, name: str) -> None:
            self.add_service(zc_inst, type_, name)

    listener = _Listener()
    browsers = [ServiceBrowser(zc, stype, listener) for stype in MDNS_SERVICE_BRAND_MAP]
    try:
        await asyncio.sleep(timeout)
    finally:
        for browser in browsers:
            try:
                browser.cancel()
            except Exception:  # pragma: no cover
                pass
    return found


async def _probe_onkyo_eiscp_udp(timeout: float = 1.0) -> list[DiscoveredAppliance]:
    """Send Onkyo/Pioneer/Integra eISCP discovery UDP broadcast on port 60128."""
    from .adapters.multimedia import build_eiscp_packet, parse_eiscp_response  # noqa: PLC0415

    def _run_udp() -> list[DiscoveredAppliance]:
        results: list[DiscoveredAppliance] = []
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(timeout)
        try:
            sock.sendto(build_eiscp_packet("ECNQSTN").replace(b"!1", b"!x"), ("255.255.255.255", 60128))
            while True:
                try:
                    data, addr = sock.recvfrom(1024)
                except (TimeoutError, OSError):
                    break
                parsed = parse_eiscp_response(data)
                if parsed and parsed.startswith("ECN"):
                    model = parsed[3:].split("/")[0].strip() or "Onkyo AVR"
                    results.append(
                        DiscoveredAppliance(
                            brand="onkyo",
                            host=addr[0],
                            port=60128,
                            name=model,
                            service_type="udp:60128",
                        )
                    )
        except OSError:
            pass
        finally:
            sock.close()
        return results

    try:
        return await asyncio.to_thread(_run_udp)
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.debug("Onkyo eISCP UDP probe error: %s", err)
        return []


async def async_discover_local_appliances(
    hass: HomeAssistant, timeout: float = 2.0
) -> list[DiscoveredAppliance]:
    """Run mDNS + UDP local discovery and return deduplicated appliances."""
    mdns_res, udp_res, onkyo_res = await asyncio.gather(
        _browse_mdns(hass, timeout=timeout),
        _probe_irobot_udp(timeout=min(timeout, 1.2)),
        _probe_onkyo_eiscp_udp(timeout=min(timeout, 1.0)),
        return_exceptions=True,
    )
    combined: list[DiscoveredAppliance] = []
    seen: set[tuple[str, str]] = set()
    for batch in (mdns_res, udp_res, onkyo_res):
        if not isinstance(batch, list):
            continue
        for item in batch:
            key = (item.brand, item.host)
            if key not in seen:
                seen.add(key)
                combined.append(item)
    return combined
