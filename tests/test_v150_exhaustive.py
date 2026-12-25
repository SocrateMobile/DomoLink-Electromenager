"""Tests unitaires exhaustifs pour la v1.5.0 :
- Installation 1-clic depuis le Scan réseau (sans boucle de découverte)
- Onkyo TX-NR656 (NRI XML, volmax=200, filtrage broadcast eISCP, toutes commandes)
- Plateformes HA multimédia (media_player, number, select booléens)
- Nouveaux adaptateurs APK (Klipsch, B&W, Hisense TV, TCL TV) & SmartThings TV/Audio
- Endpoints corrigés (Devialet, Cambridge Audio, Bang & Olufsen Mozart)
"""
from __future__ import annotations

import asyncio
import json
import struct
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from custom_components.domolink_electromenager.adapters.multimedia import (
    DevialetAdapter,
    OnkyoAdapter,
    parse_onkyo_nri_xml,
)


def _build_eiscp_packet(cmd: str) -> bytes:
    payload = f"{cmd}\r\n".encode("ascii")
    return b"ISCP" + struct.pack(">IIBBH", 16, len(payload), 1, 0, 0) + payload
from custom_components.domolink_electromenager.adapters.multimedia_extended import (
    BangOlufsenAdapter,
)
from custom_components.domolink_electromenager.adapters.multimedia_more import (
    BowersWilkinsAdapter,
    CambridgeAudioAdapter,
    HisenseTvAdapter,
    KlipschAdapter,
    TclTvAdapter,
)
from custom_components.domolink_electromenager.adapters.smartthings import (
    SmartThingsAdapter,
)
from custom_components.domolink_electromenager.const import (
    CMD_NEXT_TRACK,
    CMD_PAUSE,
    CMD_POWER_OFF,
    CMD_POWER_ON,
    CMD_PREVIOUS_TRACK,
    CMD_RECALL_PRESET,
    CMD_SELECT_SOURCE,
    CMD_SEND_KEY,
    CMD_SET_MUTE,
    CMD_SET_NUMERIC,
    CMD_SET_OPTION,
    CMD_SET_REPEAT,
    CMD_SET_SHUFFLE,
    CMD_SET_VOLUME,
    CMD_START,
    CMD_STOP,
)
from custom_components.domolink_electromenager.discovery import (
    infer_brand_from_zeroconf,
)
from custom_components.domolink_electromenager.models import (
    ApplianceCategory,
    ApplianceDevice,
)


class _FakeResp:
    def __init__(self, status: int = 200, data: Any = None, text: str | None = None) -> None:
        self.status = status
        self._data = data
        self._text = text if text is not None else (json.dumps(data) if data is not None else "")

    async def __aenter__(self) -> "_FakeResp":
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def json(self, **kwargs: Any) -> Any:
        if self._data is not None:
            return self._data
        return json.loads(self._text) if self._text else {}

    async def text(self) -> str:
        return self._text


def _mock_session(responses: list[_FakeResp]) -> MagicMock:
    queue = list(responses)

    def _next(*args: Any, **kwargs: Any) -> _FakeResp:
        return queue.pop(0) if queue else _FakeResp(200, {})

    sess = MagicMock()
    sess.get = MagicMock(side_effect=_next)
    sess.post = MagicMock(side_effect=_next)
    sess.put = MagicMock(side_effect=_next)
    sess.request = MagicMock(side_effect=_next)
    return sess


# ── 1. Onkyo TX-NR656 : NRI XML, volmax=200, socket unique, broadcast filter ─

SAMPLE_TX_NR656_NRI = """<?xml version="1.0" encoding="utf-8"?>
<response status="ok">
  <device id="TX-NR656">
    <brand>ONKYO</brand>
    <model>TX-NR656</model>
    <friendlyname>Ampli Salon TX-NR656</friendlyname>
    <firmwareversion>1151-9000-1070-0010</firmwareversion>
    <zonelist>
      <zone id="1" value="1" name="Main" volmax="200" volstep="1"/>
      <zone id="2" value="1" name="Zone2" volmax="200" volstep="1"/>
      <zone id="3" value="0" name="Zone3" volmax="200" volstep="1"/>
    </zonelist>
    <selectorlist>
      <selector id="01" value="1" name="CBL/SAT"/>
      <selector id="02" value="1" name="GAME"/>
      <selector id="10" value="1" name="BD/DVD"/>
      <selector id="2B" value="1" name="NET"/>
      <selector id="99" value="0" name="UNUSED"/>
    </selectorlist>
  </device>
</response>"""


def test_onkyo_parse_nri_xml_tx_nr656() -> None:
    parsed = parse_onkyo_nri_xml(SAMPLE_TX_NR656_NRI)
    assert "TX-NR656" in parsed["model"]
    assert parsed["friendly_name"] == "Ampli Salon TX-NR656"
    assert parsed["main_volmax"] == 200
    assert parsed["zone2_enabled"] is True
    assert parsed["zone3_enabled"] is False
    assert parsed["selectors"] == {
        "01": "CBL/SAT",
        "02": "GAME",
        "10": "BD/DVD",
        "2B": "NET",
    }


def test_onkyo_eiscp_batch_filters_unsolicited_broadcast_and_scales_volmax_200() -> None:
    """Vérifie le filtrage des trames NTM/FLD non sollicitées et le scaling volmax=200."""
    # Construire un flux binaire eISCP contenant des trames broadcast intercalées
    stream_bytes = (
        _build_eiscp_packet("!1NTM00:12/03:45")  # unsolicited broadcast -> doit être ignoré
        + _build_eiscp_packet("!1PWR01")
        + _build_eiscp_packet("!1FLD414243")      # unsolicited display -> doit être ignoré
        + _build_eiscp_packet("!1MVL64")          # 0x64 = 100 / 200 -> 50%
        + _build_eiscp_packet("!1AMT00")
        + _build_eiscp_packet("!1SLI10")          # BD/DVD
        + _build_eiscp_packet("!1LMD00")          # Stereo
        + _build_eiscp_packet("!1ZPW01")          # Zone 2 ON
        + _build_eiscp_packet("!1ZVL32")          # Zone 2 vol = 50/200 = 25%
        + _build_eiscp_packet("!1NTIInterstellar")
        + _build_eiscp_packet("!1NATHans Zimmer")
        + _build_eiscp_packet("!1IFADolby Atmos,48 kHz")
    )

    class _FakeReader:
        def __init__(self, data: bytes) -> None:
            self._buf = bytearray(data)

        async def read(self, n: int = 8192) -> bytes:
            if not self._buf:
                return b""
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out

        async def readexactly(self, n: int) -> bytes:
            if len(self._buf) < n:
                raise asyncio.IncompleteReadError(bytes(self._buf), n)
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out

    class _FakeWriter:
        def __init__(self) -> None:
            self.written: list[bytes] = []

        def write(self, data: bytes) -> None:
            self.written.append(data)

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    adapter = OnkyoAdapter(_mock_session([]), {"host": "192.168.1.21", "port": 60128}, "e_onkyo")
    # Pré-charger le cache NRI XML comme si !1NRIQSTN avait déjà répondu
    adapter._nri_profile = parse_onkyo_nri_xml(SAMPLE_TX_NR656_NRI)

    reader = _FakeReader(stream_bytes)
    writer = _FakeWriter()

    async def _fake_open_conn(host: str, port: int) -> tuple[_FakeReader, _FakeWriter]:
        return reader, writer

    with patch("asyncio.open_connection", side_effect=_fake_open_conn):
        devs = asyncio.run(adapter.async_fetch_appliances())

    assert len(devs) == 1
    d = devs[0]
    assert d.name == "Ampli Salon TX-NR656"
    assert "TX-NR656" in d.model
    assert d.is_on is True
    assert d.extra["volume_pct"] == 50
    assert d.extra["volume_level"] == 0.5
    assert d.extra["source"] == "BD/DVD"
    assert d.extra["zone2_power"] == "on"
    assert d.extra["media_title"] == "Interstellar"
    assert d.extra["media_artist"] == "Hans Zimmer"
    assert "Dolby Atmos" in d.extra["audio_format"]
    assert "bass" in d.extra["numeric_controls"]
    assert "zone2_volume" in d.extra["numeric_controls"]

    # Vérifier l'exécution de toutes les commandes Onkyo
    sent_cmds: list[str] = []

    async def _fake_batch(
        commands: list[str],
        expect_prefixes: tuple[str, ...] = (),
        read_timeout: float = 2.0,
    ) -> dict[str, str]:
        sent_cmds.extend(commands)
        return {}

    adapter._eiscp_batch = _fake_batch  # type: ignore[method-assign]
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_VOLUME, {"volume": 0.5}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_VOLUME, {"volume": 1.0}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_MUTE, {"muted": True}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SELECT_SOURCE, {"source": "BD/DVD"}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_OPTION, {"option": "listening_mode", "value": "Movie"}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_OPTION, {"option": "zone2_power", "value": "on"}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_START))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_NEXT_TRACK))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_NUMERIC, {"control": "bass", "value": 4}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SET_NUMERIC, {"control": "subwoofer_level", "value": 3}))
    asyncio.run(adapter.async_execute_command(d.native_id, CMD_SEND_KEY, {"key": "up"}))

    assert "MVL64" in sent_cmds     # 50% de 200 = 100 = 0x64
    assert "MVLC8" in sent_cmds     # 100% de 200 = 200 = 0xC8
    assert "AMT01" in sent_cmds
    assert "SLI10" in sent_cmds
    assert "LMDMOVIE" in sent_cmds
    assert "ZPW01" in sent_cmds
    assert "NTCPLAY" in sent_cmds
    assert "NTCTRUP" in sent_cmds
    assert any(c.startswith("TFRB") or c.startswith("CTLB") for c in sent_cmds)
    assert "SWL+3" in sent_cmds
    assert "OSDUP" in sent_cmds


# ── 2. Nouveaux adaptateurs APK + Endpoints corrigés + SmartThings TV ────────


def test_new_apk_adapters_and_fixed_endpoints() -> None:
    # Devialet : URL corrigée /groups/current/sources/current/soundControl/volume
    dev_sess = _mock_session([_FakeResp(200, {})])
    dev = DevialetAdapter(dev_sess, {"host": "192.168.1.50"}, "e_dev")
    asyncio.run(dev.async_execute_command("192.168.1.50", CMD_SET_VOLUME, {"volume": 0.45}))
    assert any(
        "/groups/current/sources/current/soundControl/volume" in str(c.args)
        for c in dev_sess.request.call_args_list
    )

    # Cambridge Audio : WebSocket SMOIP avec URL corrigée /zone/now_playing
    ca_paths: list[str] = []
    ca_replies = [
        {"params": {"data": {"name": "CXN V2", "model": "CXN V2"}}},
        {"params": {"data": {"power": True, "volume_percent": 42, "mute": False, "source": "USB"}}},
        {"params": {"data": {"state": "play", "metadata": {"title": "Time", "artist": "Pink Floyd"}}}},
    ]

    class _FakeWs:
        async def __aenter__(self) -> "_FakeWs":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        async def send_json(self, payload: dict[str, Any]) -> None:
            ca_paths.append(str(payload.get("path")))

        async def receive_json(self, timeout: float = 3.0) -> dict[str, Any]:
            return ca_replies.pop(0) if ca_replies else {}

    ca_sess = _mock_session([])
    ca_sess.ws_connect = MagicMock(return_value=_FakeWs())
    ca = CambridgeAudioAdapter(ca_sess, {"host": "192.168.1.51"}, "e_ca")
    ca_devs = asyncio.run(ca.async_fetch_appliances())
    assert ca_devs[0].extra["volume_pct"] == 42
    assert ca_devs[0].extra["media_title"] == "Time"
    assert "/zone/now_playing" in ca_paths

    # Bang & Olufsen Mozart REST (/api/v1/*) sur port 80
    bo_sess = _mock_session(
        [
            _FakeResp(200, {"volume": {"level": {"level": 55}, "muted": {"muted": False}}, "state": {"value": "play"}, "source": {"friendlyName": "Spotify"}}),
            _FakeResp(200, {"level": 55, "muted": False}),
            _FakeResp(200, {}),
        ]
    )
    bo = BangOlufsenAdapter(bo_sess, {"host": "192.168.1.52", "port": 80}, "e_bo_mozart")
    bo_devs = asyncio.run(bo.async_fetch_appliances())
    assert bo_devs[0].brand == "bang_olufsen"
    assert bo_devs[0].extra["volume_pct"] == 55
    asyncio.run(bo.async_execute_command(bo_devs[0].native_id, CMD_SET_VOLUME, {"volume": 0.6}))
    assert any(
        "/api/v1/output/volume/speaker" in str(c.args)
        for c in bo_sess.request.call_args_list
    )

    # Klipsch Connect (StreamUnlimited SUES800)
    kl_sess = _mock_session(
        [
            _FakeResp(200, [{"type": "i32_", "i32_": 48}]),
            _FakeResp(200, [{"type": "bool_", "bool_": False}]),
            _FakeResp(200, {}),
        ]
    )
    kl = KlipschAdapter(kl_sess, {"host": "192.168.1.53"}, "e_kl")
    kl_devs = asyncio.run(kl.async_fetch_appliances())
    assert kl_devs[0].brand == "klipsch"
    assert kl_devs[0].extra["volume_pct"] == 48

    # Bowers & Wilkins (Formation / StreamUnlimited)
    bw_sess = _mock_session(
        [
            _FakeResp(200, [{"type": "i32_", "i32_": 36}]),
            _FakeResp(200, [{"type": "bool_", "bool_": False}]),
            _FakeResp(200, {}),
        ]
    )
    bw = BowersWilkinsAdapter(bw_sess, {"host": "192.168.1.54"}, "e_bw")
    bw_devs = asyncio.run(bw.async_fetch_appliances())
    assert bw_devs[0].brand == "bowers_wilkins"
    assert bw_devs[0].extra["volume_pct"] == 36

    # Hisense TV (VIDAA MQTT TCP 36669) & TCL TV (MagiConnect TCP 4123)
    class _DummyWriter:
        def write(self, data: bytes) -> None:
            return None

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def _fake_tcp(host: str, port: int) -> tuple[MagicMock, _DummyWriter]:
        return MagicMock(), _DummyWriter()

    with patch("asyncio.open_connection", side_effect=_fake_tcp):
        hi_sess = _mock_session([])
        hi = HisenseTvAdapter(hi_sess, {"host": "192.168.1.55"}, "e_hi")
        hi_devs = asyncio.run(hi.async_fetch_appliances())
        assert hi_devs[0].brand == "hisense_tv"
        assert hi_devs[0].category == ApplianceCategory.TV

        tcl_sess = _mock_session([])
        tcl = TclTvAdapter(tcl_sess, {"host": "192.168.1.56"}, "e_tcl")
        tcl_devs = asyncio.run(tcl.async_fetch_appliances())
        assert tcl_devs[0].brand == "tcl_tv"
        assert tcl_devs[0].category == ApplianceCategory.TV

    # Zeroconf inference for new brands
    assert infer_brand_from_zeroconf("_sues800device._tcp.local.", "Klipsch Flexus") == "klipsch"
    assert infer_brand_from_zeroconf("_eva-mesh._tcp.local.", "Formation Duo") == "bowers_wilkins"
    assert infer_brand_from_zeroconf("_bangolufsen._tcp.local.", "Beosound") == "bang_olufsen"


def test_smartthings_tv_volume_mute_and_source() -> None:
    st_sess = _mock_session([_FakeResp(200, {})])
    st = SmartThingsAdapter(st_sess, {"token": "pat-123"}, "e_st")
    raw_tv = {
        "deviceId": "tv-1",
        "label": "Samsung 7 Series (49)",
        "name": "UE49NU7105",
        "ocf": {"ocfDeviceType": "oic.d.tv", "modelNumber": "UE49NU7105"},
    }
    status = {
        "components": {
            "main": {
                "switch": {"switch": {"value": "on"}},
                "audioVolume": {"volume": {"value": 34}},
                "audioMute": {"mute": {"value": "unmuted"}},
                "mediaInputSource": {
                    "inputSource": {"value": "HDMI1"},
                    "supportedInputSources": {"value": ["digitalTv", "HDMI1", "HDMI2"]},
                },
                "tvChannel": {"tvChannelName": {"value": "Arte HD"}},
            }
        }
    }
    dev = st.normalize_appliance(raw_tv, status)
    assert dev.category == ApplianceCategory.TV
    assert dev.is_on is True
    assert dev.extra["volume_pct"] == 34
    assert dev.extra["is_volume_muted"] is False
    assert dev.extra["source"] == "HDMI1"
    assert dev.extra["media_title"] == "Arte HD"

    asyncio.run(st.async_execute_command("tv-1", CMD_SET_VOLUME, {"volume": 0.42}))
    body = st_sess.request.call_args.kwargs["json"]
    assert body["commands"][0]["capability"] == "audioVolume"
    assert body["commands"][0]["arguments"] == [42]

    asyncio.run(st.async_execute_command("tv-1", CMD_SET_MUTE, {"muted": True}))
    body = st_sess.request.call_args.kwargs["json"]
    assert body["commands"][0]["capability"] == "audioMute"
    assert body["commands"][0]["command"] == "mute"

    asyncio.run(st.async_execute_command("tv-1", CMD_SELECT_SOURCE, {"source": "HDMI2"}))
    body = st_sess.request.call_args.kwargs["json"]
    assert body["commands"][0]["capability"] == "mediaInputSource"
    assert body["commands"][0]["arguments"] == ["HDMI2"]


# ── 3. Plateformes HA : media_player, select (booléens), number ──────────────


def test_ha_multimedia_entities_execute_commands_without_attribute_error() -> None:
    """Vérifie que media_player utilise async_execute_command, select normalise les booléens, et number expose numeric_controls."""
    import types
    from enum import Enum, IntFlag

    # Installer des stubs légers pour les sous-modules HA absents en environnement test pur Python
    if "homeassistant.components" in sys.modules:
        sys.modules["homeassistant.components"].__path__ = []  # type: ignore[attr-defined]
    if "homeassistant.components.media_player" not in sys.modules:
        mp_mod = types.ModuleType("homeassistant.components.media_player")

        class MediaPlayerDeviceClass(str, Enum):
            TV = "tv"
            RECEIVER = "receiver"
            SPEAKER = "speaker"

        class MediaPlayerState(str, Enum):
            OFF = "off"
            ON = "on"
            IDLE = "idle"
            PLAYING = "playing"
            PAUSED = "paused"

        class MediaPlayerEntityFeature(IntFlag):
            PAUSE = 1
            VOLUME_SET = 4
            VOLUME_MUTE = 8
            PREVIOUS_TRACK = 16
            NEXT_TRACK = 32
            TURN_ON = 128
            TURN_OFF = 256
            VOLUME_STEP = 1024
            SELECT_SOURCE = 2048
            STOP = 4096
            PLAY = 16384
            SHUFFLE_SET = 32768
            SELECT_SOUND_MODE = 65536
            REPEAT_SET = 262144

        class MediaPlayerEntity:
            pass

        mp_mod.MediaPlayerDeviceClass = MediaPlayerDeviceClass  # type: ignore[attr-defined]
        mp_mod.MediaPlayerState = MediaPlayerState  # type: ignore[attr-defined]
        mp_mod.MediaPlayerEntityFeature = MediaPlayerEntityFeature  # type: ignore[attr-defined]
        mp_mod.MediaPlayerEntity = MediaPlayerEntity  # type: ignore[attr-defined]
        sys.modules["homeassistant.components.media_player"] = mp_mod

    if "homeassistant.components.select" not in sys.modules:
        sel_mod = types.ModuleType("homeassistant.components.select")

        class SelectEntity:
            pass

        sel_mod.SelectEntity = SelectEntity  # type: ignore[attr-defined]
        sys.modules["homeassistant.components.select"] = sel_mod

    if "homeassistant.components.number" not in sys.modules:
        num_mod = types.ModuleType("homeassistant.components.number")

        class NumberEntity:
            pass

        class NumberMode(str, Enum):
            AUTO = "auto"
            BOX = "box"
            SLIDER = "slider"

        num_mod.NumberEntity = NumberEntity  # type: ignore[attr-defined]
        num_mod.NumberMode = NumberMode  # type: ignore[attr-defined]
        sys.modules["homeassistant.components.number"] = num_mod

    from custom_components.domolink_electromenager.media_player import (
        DomoLinkMultimediaPlayer,
    )
    from custom_components.domolink_electromenager.number import (
        DomoLinkNumericControlNumber,
    )
    from custom_components.domolink_electromenager.select import (
        DomoLinkOptionSelect,
    )

    device = ApplianceDevice(
        uid="e1:onkyo:tx-nr656",
        entry_id="e1",
        native_id="tx-nr656",
        brand="onkyo",
        brand_display="Onkyo",
        adapter="OnkyoAdapter",
        model="TX-NR656",
        name="Onkyo TX-NR656",
        category=ApplianceCategory.AVR,
        state="running",
        is_on=True,
        supports_power=True,
        supported_programs=["BD/DVD", "GAME"],
        supported_options={"zone2_power": ["on", "off"], "listening_mode": ["Stereo", "Movie"]},
        extra={
            "volume_level": 0.5,
            "volume_pct": 50,
            "is_volume_muted": False,
            "source": "BD/DVD",
            "source_list": ["BD/DVD", "GAME"],
            "listening_mode": "Stereo",
            "zone2_power": False,
            "media_title": "Inception",
            "media_artist": "Hans Zimmer",
            "shuffle": False,
            "repeat": "off",
            "numeric_controls": {
                "bass": {"label": "Graves", "min": -10, "max": 10, "step": 2, "value": 2, "unit": "dB"},
            },
        },
    )

    coord = MagicMock()
    coord.data = {device.uid: device}
    coord.async_execute_command = AsyncMock()
    # S'assurer qu'il n'y a PAS de méthode async_send_command sur le coordinator
    del coord.async_send_command

    mp = DomoLinkMultimediaPlayer(coord, device.uid)
    assert mp.volume_level == 0.5
    assert mp.source == "BD/DVD"
    assert mp.media_title == "Inception"
    assert mp.sound_mode == "Stereo"

    asyncio.run(mp.async_set_volume_level(0.65))
    asyncio.run(mp.async_mute_volume(True))
    asyncio.run(mp.async_select_source("GAME"))
    asyncio.run(mp.async_select_sound_mode("Movie"))
    asyncio.run(mp.async_media_play())
    asyncio.run(mp.async_media_pause())
    asyncio.run(mp.async_media_stop())
    asyncio.run(mp.async_media_next_track())
    asyncio.run(mp.async_media_previous_track())
    asyncio.run(mp.async_set_shuffle(True))
    asyncio.run(mp.async_set_repeat("all"))
    asyncio.run(mp.async_turn_off())
    asyncio.run(mp.async_turn_on())

    cmds = [call.args[1] for call in coord.async_execute_command.call_args_list]
    assert CMD_SET_VOLUME in cmds
    assert CMD_SET_MUTE in cmds
    assert CMD_SELECT_SOURCE in cmds
    assert CMD_SET_OPTION in cmds
    assert CMD_START in cmds
    assert CMD_PAUSE in cmds
    assert CMD_STOP in cmds
    assert CMD_NEXT_TRACK in cmds
    assert CMD_PREVIOUS_TRACK in cmds
    assert CMD_SET_SHUFFLE in cmds
    assert CMD_SET_REPEAT in cmds
    assert CMD_POWER_OFF in cmds
    assert CMD_POWER_ON in cmds

    # Select : booléen False normalisé en "off" (garanti présent dans ["on", "off"])
    sel = DomoLinkOptionSelect(coord, device.uid, "zone2_power")
    assert sel.current_option == "off"

    # Number : numeric_controls
    num = DomoLinkNumericControlNumber(
        coord, device.uid, "bass", device.extra["numeric_controls"]["bass"]
    )
    assert num.native_value == 2.0
    asyncio.run(num.async_set_native_value(4.0))
    assert coord.async_execute_command.call_args.args[1] == CMD_SET_NUMERIC
    assert coord.async_execute_command.call_args.args[2] == {"control": "bass", "value": 4.0}


# ── 4. Flux Scan 1-clic (zéro boucle de découverte) ──────────────────────────


def test_scan_and_panel_discovery_create_entry_directly_without_loop() -> None:
    """Sélectionner un appareil local_only dans async_step_scan ou panel_discovery crée l'entrée directement."""
    from custom_components.domolink_electromenager.config_flow import (
        DomoLinkElectroConfigFlow,
    )
    from custom_components.domolink_electromenager.discovery import DiscoveredAppliance

    flow = DomoLinkElectroConfigFlow()
    flow.hass = MagicMock()
    flow._async_current_entries = MagicMock(return_value=[])
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock()
    flow.async_create_entry = MagicMock(side_effect=lambda **kw: {"type": "create_entry", **kw})

    with patch.object(OnkyoAdapter, "async_authenticate", new=AsyncMock(return_value=None)):
        # Cas 1 : async_step_panel_discovery sur Onkyo (local_only) -> crée l'entrée directement
        res_panel = asyncio.run(
            flow.async_step_panel_discovery(
                {"brand": "onkyo", "host": "192.168.1.21", "port": 60128, "name": "TX-NR656"}
            )
        )
        assert res_panel["type"] == "create_entry"
        assert res_panel["data"]["brand"] == "onkyo"
        assert res_panel["data"]["host"] == "192.168.1.21"

        # Cas 2 : async_step_scan sur Onkyo (local_only) -> crée l'entrée directement sans repasser par async_step_user
        flow2 = DomoLinkElectroConfigFlow()
        flow2.hass = MagicMock()
        flow2._async_current_entries = MagicMock(return_value=[])
        flow2.async_set_unique_id = AsyncMock()
        flow2._abort_if_unique_id_configured = MagicMock()
        flow2.async_create_entry = MagicMock(side_effect=lambda **kw: {"type": "create_entry", **kw})
        flow2._discovered = [
            DiscoveredAppliance(
                brand="onkyo",
                name="TX-NR656",
                host="192.168.1.21",
                port=60128,
                service_type="_onkyo._tcp.local.",
            )
        ]
        res_scan = asyncio.run(flow2.async_step_scan({"discovered_device": "0"}))
        assert res_scan["type"] == "create_entry"
        assert res_scan["data"]["brand"] == "onkyo"
        assert res_scan["data"]["host"] == "192.168.1.21"

