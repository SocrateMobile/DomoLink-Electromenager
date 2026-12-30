"""Local network auto-discovery (Zeroconf/mDNS & UDP) for DomoLink Électroménager."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import logging
import re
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
    # Multimedia mDNS services (verified from official APKs)
    "_sonos._tcp.local.": ("sonos", 1400, "Sonos (UPnP local)"),
    "_devialet-http._tcp.local.": ("devialet", 80, "Devialet (IP Control)"),
    "_heos-audio._tcp.local.": ("heos", 1255, "Denon / Marantz HEOS (CLI 1255)"),
    "_airplay._tcp.local.": ("apple_tv", 7000, "Apple TV / HomePod (AirPlay)"),
    "_companion-link._tcp.local.": ("apple_tv", 7000, "Apple TV / HomePod (Companion)"),
    "_samsungmsf._tcp.local.": ("samsung_tizen", 8001, "Samsung TV Tizen (Local)"),
    "_yamaha._tcp.local.": ("yamaha", 80, "Yamaha MusicCast"),
    "_linkplay._tcp.local.": ("wiim", 443, "WiiM / LinkPlay"),
    "_musc._tcp.local.": ("bluos", 11000, "BluOS (Bluesound / NAD)"),
    "_leo._tcp.local.": ("focal_naim", 15081, "Focal & Naim"),
    "_bose-passport._tcp.local.": ("bose", 8090, "Bose"),
    "_smoip._tcp.local.": ("cambridge_audio", 80, "Cambridge Audio StreamMagic"),
    "_sennheiser._tcp.local.": ("sennheiser", 80, "Sennheiser AMBEO"),
    "_googlecast._tcp.local.": ("google_cast", 8008, "Google Cast / Google TV"),
    "_androidtvremote2._tcp.local.": ("google_cast", 8008, "Android TV / Google TV / Shield"),
    "_sues800device._tcp.local.": ("klipsch", 80, "Klipsch Connect"),
    "_eva-mesh._tcp.local.": ("bowers_wilkins", 80, "Bowers & Wilkins Formation"),
    "_bangolufsen._tcp.local.": ("bang_olufsen", 80, "Bang & Olufsen Mozart"),
    "_spotify-connect._tcp.local.": ("spotify", 80, "Spotify Connect"),
    "_xbmc-jsonrpc-h._tcp.local.": ("kodi", 8080, "Kodi (JSON-RPC)"),
    "_raop._tcp.local.": ("apple_tv", 7000, "AirPlay Audio / HomePod"),
    "_pjlink._tcp.local.": ("pjlink", 4352, "Vidéoprojecteur PJLink"),
}

_HA_DOMAIN_TO_BRAND: dict[str, tuple[str, int]] = {
    "denonavr": ("denon", 8080),
    "heos": ("heos", 1255),
    "onkyo": ("onkyo", 60128),
    "sonos": ("sonos", 1400),
    "cast": ("google_cast", 8008),
    "webostv": ("lg_webos", 3000),
    "samsungtv": ("samsung_tizen", 8001),
    "braviatv": ("sony_bravia", 80),
    "yamaha_musiccast": ("yamaha", 80),
    "kodi": ("kodi", 8080),
    "apple_tv": ("apple_tv", 7000),
    "roku": ("roku", 8060),
    "philips_js": ("philips_tv", 1925),
    "panasonic_viera": ("panasonic_tv", 55000),
    "bose": ("bose", 8090),
    "bluos": ("bluos", 11000),
    "kef": ("kef", 80),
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
    haystack = f"{stype} {name} {properties or ''}".lower()
    # For generic multi-vendor services (Spotify Connect, AirPlay, RAOP, Companion Link, Sues800),
    # never map blindly — inspect device name / TXT properties for an explicit brand token.
    _GENERIC_MULTI_VENDOR = (
        "_spotify-connect._tcp.local.",
        "_raop._tcp.local.",
        "_airplay._tcp.local.",
        "_companion-link._tcp.local.",
        "_sues800device._tcp.local.",
    )
    if stype in MDNS_SERVICE_BRAND_MAP and stype not in _GENERIC_MULTI_VENDOR:
        return MDNS_SERVICE_BRAND_MAP[stype][0]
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
        ("heos", "heos"),
        ("appletv", "apple_tv"),
        ("apple tv", "apple_tv"),
        ("homepod", "apple_tv"),
        ("firetv", "fire_tv"),
        ("aftv", "fire_tv"),
        ("samsungmsf", "samsung_tizen"),
        ("tizen", "samsung_tizen"),
        ("jbl", "jbl"),
        ("harman", "harman_kardon"),
        ("marshall", "marshall"),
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
        ("klipsch", "klipsch"),
        ("bowers", "bowers_wilkins"),
        ("eva-mesh", "bowers_wilkins"),
        ("hisense", "hisense_tv"),
        ("vidaa", "hisense_tv"),
        ("tcl", "tcl_tv"),
    ):
        if token in haystack:
            return brand
    if stype in MDNS_SERVICE_BRAND_MAP and stype not in _GENERIC_MULTI_VENDOR:
        return MDNS_SERVICE_BRAND_MAP[stype][0]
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


def _decode_txt_properties(props: dict[Any, Any] | None) -> dict[str, str]:
    """Decode bytes/str mDNS TXT properties into a lowercase-keyed dict."""
    if not isinstance(props, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in props.items():
        key = k.decode("utf-8", errors="ignore") if isinstance(k, (bytes, bytearray)) else str(k)
        if v is None:
            continue
        val = v.decode("utf-8", errors="ignore") if isinstance(v, (bytes, bytearray)) else str(v)
        val = val.strip()
        if val:
            out[key.lower()] = val
    return out


def _clean_discovered_name(raw_name: str, props: dict[Any, Any] | None = None, brand_label: str = "") -> str:
    """Return a clean human-readable device name from mDNS TXT records or service name."""
    txt = _decode_txt_properties(props)
    fn = txt.get("fn") or txt.get("friendlyname") or txt.get("dn") or txt.get("name")
    md = txt.get("md") or txt.get("model") or txt.get("ty")
    if fn and md and md.lower() not in fn.lower():
        return f"{fn} ({md})"
    if fn:
        return fn
    if md:
        return md

    base = raw_name.split(".")[0].strip()
    # Strip trailing hex UUID / MAC / Matter Fabric-Node IDs
    base = re.sub(r"[-_][0-9a-fA-F]{12,}$", "", base).strip()
    # If what remains is still a pure hex / fabric-node identifier, fall back to brand label
    if not base or re.fullmatch(r"[0-9a-fA-F:-]{8,}", base):
        return brand_label or "Appareil détecté"
    return re.sub(r"[-_]+", " ", base).strip()


def _pick_preferred_address(addrs: list[str]) -> str | None:
    """Prefer IPv4 addresses over IPv6 link-local/ULA addresses."""
    if not addrs:
        return None
    for addr in addrs:
        if ":" not in addr:
            return addr
    return addrs[0]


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
            host = _pick_preferred_address(addrs)
            if not host:
                return
            props = getattr(info, "properties", None)
            brand = infer_brand_from_zeroconf(type_, name, props)
            if not brand:
                return
            key = (brand, host)
            if key in seen:
                return
            seen.add(key)
            brand_label = MDNS_SERVICE_BRAND_MAP.get(type_, ("", 80, brand))[2]
            friendly_name = _clean_discovered_name(name, props, brand_label)
            found.append(
                DiscoveredAppliance(
                    brand=brand,
                    host=host,
                    port=info.port or MDNS_SERVICE_BRAND_MAP.get(type_, ("", 80, ""))[1],
                    name=friendly_name,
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


def _infer_brand_from_text(text: str, loc_port: int = 0) -> tuple[str, int, str] | None:
    """Infer (brand_key, default_port, label) from SSDP headers or device XML."""
    low = text.lower()
    if any(k in low for k in ("denon", "marantz", "aiosdevice", "act-denon")):
        return ("denon", 8080 if loc_port in (8080, 60006) else (loc_port or 80), "Denon / Marantz AVR")
    if "sonos" in low:
        return ("sonos", 1400, "Sonos")
    if "roku" in low:
        return ("roku", 8060, "Roku / TCL")
    if "webos" in low or "lg electronics" in low or "lge" in low:
        return ("lg_webos", 3000, "LG webOS TV")
    if "samsung" in low and any(k in low for k in ("tizen", "mediarenderer", "dmr", "tv")):
        return ("samsung_tizen", 8001, "Samsung TV")
    if "sony" in low and any(k in low for k in ("bravia", "mediarenderer", "scalar")):
        return ("sony_bravia", 80, "Sony BRAVIA")
    if "yamaha" in low:
        return ("yamaha", 80, "Yamaha MusicCast")
    if "panasonic" in low or "viera" in low:
        return ("panasonic_tv", 55000, "Panasonic Viera TV")
    if "philips" in low and any(k in low for k in ("tv", "jointspace", "tpvision")):
        return ("philips_tv", 1925, "Philips TV")
    if "kodi" in low or "xbmc" in low:
        return ("kodi", 8080, "Kodi")
    if "kef" in low:
        return ("kef", 80, "KEF Connect")
    if "bose" in low:
        return ("bose", 8090, "Bose")
    return None


async def _probe_ssdp_udp(hass: HomeAssistant, timeout: float = 1.2) -> list[DiscoveredAppliance]:
    """Send UPnP/SSDP M-SEARCH multicast and enrich results from LOCATION XML."""

    def _run_ssdp() -> tuple[list[DiscoveredAppliance], list[tuple[str, str, int]]]:
        results: list[DiscoveredAppliance] = []
        locations: list[tuple[str, str, int]] = []
        seen_hosts: set[tuple[str, str]] = set()
        seen_locs: set[str] = set()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(timeout)
        queries = (
            "M-SEARCH * HTTP/1.1\r\n"
            "HOST: 239.255.255.250:1900\r\n"
            "MAN: \"ssdp:discover\"\r\n"
            "MX: 1\r\n"
            "ST: urn:schemas-denon-com:device:AiosDevice:1\r\n\r\n",
            "M-SEARCH * HTTP/1.1\r\n"
            "HOST: 239.255.255.250:1900\r\n"
            "MAN: \"ssdp:discover\"\r\n"
            "MX: 1\r\n"
            "ST: ssdp:all\r\n\r\n",
        )
        try:
            for q in queries:
                sock.sendto(q.encode("ascii"), ("239.255.255.250", 1900))
            while True:
                try:
                    data, addr = sock.recvfrom(4096)
                except (TimeoutError, OSError):
                    break
                host = addr[0]
                text = data.decode("utf-8", errors="ignore")
                loc_url_m = re.search(r"location:\s*(https?://[^\r\n]+)", text, re.IGNORECASE)
                loc_url = loc_url_m.group(1).strip() if loc_url_m else ""
                loc_port_m = re.search(r"https?://[^/:]+:(\d+)", loc_url)
                loc_port = int(loc_port_m.group(1)) if loc_port_m else 0

                if loc_url and loc_url not in seen_locs and len(locations) < 12:
                    seen_locs.add(loc_url)
                    locations.append((host, loc_url, loc_port))

                inferred = _infer_brand_from_text(text, loc_port)
                if inferred:
                    brand, port, label = inferred
                    if (brand, host) not in seen_hosts:
                        seen_hosts.add((brand, host))
                        results.append(
                            DiscoveredAppliance(
                                brand=brand,
                                host=host,
                                port=port,
                                name=f"{label} ({host})",
                                service_type="ssdp:1900",
                            )
                        )
        except OSError:
            pass
        finally:
            sock.close()
        return results, locations

    try:
        results, locations = await asyncio.to_thread(_run_ssdp)
    except Exception as err:  # pragma: no cover - defensive
        _LOGGER.debug("SSDP UDP probe error: %s", err)
        return []

    # Enrich with exact friendlyName / manufacturer / modelName from LOCATION XML
    if locations:
        try:
            import aiohttp
            from homeassistant.helpers.aiohttp_client import async_get_clientsession

            session = async_get_clientsession(hass)

            async def _fetch_loc(host: str, url: str, loc_port: int) -> DiscoveredAppliance | None:
                try:
                    async with session.get(url, timeout=aiohttp.ClientTimeout(total=1.0)) as resp:
                        if resp.status >= 400:
                            return None
                        xml = await resp.text()
                except Exception:
                    return None
                inferred = _infer_brand_from_text(xml, loc_port)
                if not inferred:
                    return None
                brand, port, label = inferred
                fn = re.search(r"<friendlyName>([^<]+)</friendlyName>", xml, re.IGNORECASE)
                md = re.search(r"<modelName>([^<]+)</modelName>", xml, re.IGNORECASE)
                name = (fn.group(1).strip() if fn else "") or (md.group(1).strip() if md else f"{label} ({host})")
                return DiscoveredAppliance(
                    brand=brand,
                    host=host,
                    port=port,
                    name=name,
                    service_type="ssdp:xml",
                )

            enriched = await asyncio.gather(
                *(_fetch_loc(h, u, p) for h, u, p in locations),
                return_exceptions=True,
            )
            by_key = {(d.brand, d.host): d for d in results}
            for item in enriched:
                if isinstance(item, DiscoveredAppliance):
                    by_key[(item.brand, item.host)] = item
            results = list(by_key.values())
        except Exception:
            pass

    return results


def _discover_from_ha_entries(hass: HomeAssistant) -> list[DiscoveredAppliance]:
    """Read already-known local multimedia devices from Home Assistant config_entries (anti-VLAN/standby)."""
    found: list[DiscoveredAppliance] = []
    entries_mgr = getattr(hass, "config_entries", None)
    if entries_mgr is None or not hasattr(entries_mgr, "async_entries"):
        return found
    try:
        all_entries = entries_mgr.async_entries()
    except Exception:
        return found
    has_localthings = False
    for entry in all_entries:
        dom = str(getattr(entry, "domain", "")).lower()
        if dom == "localthings":
            if not has_localthings:
                has_localthings = True
                found.append(
                    DiscoveredAppliance(
                        brand="samsung_local",
                        host="localthings",
                        port=0,
                        name="Samsung Local (LocalThings)",
                        service_type="ha:localthings",
                    )
                )
            continue
        if dom not in _HA_DOMAIN_TO_BRAND:
            continue
        brand, default_port = _HA_DOMAIN_TO_BRAND[dom]
        data = getattr(entry, "data", None) or {}
        host = str(data.get("host") or data.get("ip_address") or "").strip()
        if not host:
            continue
        port = int(data.get("port") or default_port)
        title = str(getattr(entry, "title", "") or f"{brand} ({host})").strip()
        found.append(
            DiscoveredAppliance(
                brand=brand,
                host=host,
                port=port,
                name=title,
                service_type=f"ha:{dom}",
            )
        )
    return found


async def async_discover_local_appliances(
    hass: HomeAssistant, timeout: float = 2.0
) -> list[DiscoveredAppliance]:
    """Run mDNS + UDP + SSDP/XML + HA registry discovery and return deduplicated appliances."""
    mdns_res, udp_res, onkyo_res, ssdp_res = await asyncio.gather(
        _browse_mdns(hass, timeout=timeout),
        _probe_irobot_udp(timeout=min(timeout, 1.2)),
        _probe_onkyo_eiscp_udp(timeout=min(timeout, 1.0)),
        _probe_ssdp_udp(hass, timeout=min(timeout, 1.2)),
        return_exceptions=True,
    )
    ha_res = _discover_from_ha_entries(hass)
    combined: list[DiscoveredAppliance] = []
    by_host: dict[str, DiscoveredAppliance] = {}
    seen_brand_host: set[tuple[str, str]] = set()
    # Process native protocol probes first so Onkyo/Denon win over generic Google Cast on same IP
    for batch in (onkyo_res, ssdp_res, ha_res, udp_res, mdns_res):
        if not isinstance(batch, list):
            continue
        for item in batch:
            key = (item.brand, item.host)
            if key in seen_brand_host:
                continue
            existing = by_host.get(item.host)
            if existing is not None:
                # Keep native brand protocol over generic google_cast on the same IP
                if existing.brand != "google_cast" and item.brand == "google_cast":
                    continue
            seen_brand_host.add(key)
            by_host.setdefault(item.host, item)
            combined.append(item)
    return combined
