"""Tests for Multimedia adapters (Onkyo, Denon, Sonos, Devialet, Yamaha, PJLink, LG, Sony)."""
from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

for _pkg_name, _pkg_dir in (
    ("custom_components", PROJECT_ROOT / "custom_components"),
    (
        "custom_components.domolink_electromenager",
        PROJECT_ROOT / "custom_components" / "domolink_electromenager",
    ),
):
    if _pkg_name not in sys.modules:
        _mod = types.ModuleType(_pkg_name)
        _mod.__path__ = [str(_pkg_dir)]
        sys.modules[_pkg_name] = _mod

from custom_components.domolink_electromenager.adapters import (  # noqa: E402
    ADAPTER_REGISTRY,
    BangOlufsenAdapter,
    BluosAdapter,
    BoseAdapter,
    CambridgeAudioAdapter,
    DenonAdapter,
    DevialetAdapter,
    FocalNaimAdapter,
    GoogleCastAdapter,
    KefAdapter,
    KodiAdapter,
    LgWebOsAdapter,
    OnkyoAdapter,
    PanasonicTvAdapter,
    PhilipsTvAdapter,
    PjlinkAdapter,
    RokuAdapter,
    SennheiserAdapter,
    SonosAdapter,
    SonyBraviaAdapter,
    SpotifyConnectAdapter,
    WiimAdapter,
    YamahaAdapter,
)
from custom_components.domolink_electromenager.adapters.multimedia import (  # noqa: E402
    build_eiscp_packet,
    parse_eiscp_response,
)
from custom_components.domolink_electromenager.const import (  # noqa: E402
    BRANDS,
    CMD_PAUSE,
    CMD_POWER_ON,
    CMD_SELECT_SOURCE,
    CMD_SET_MUTE,
    CMD_SET_OPTION,
    CMD_SET_VOLUME,
    CMD_START,
)
from custom_components.domolink_electromenager.models import (  # noqa: E402
    MULTIMEDIA_CATEGORIES,
    ApplianceCategory,
)


class _FakeResp:
    def __init__(self, status: int = 200, payload: Any = None, text: str = "") -> None:
        self.status = status
        self._payload = payload if payload is not None else {}
        self._text = text

    async def __aenter__(self) -> _FakeResp:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def json(self, content_type: Any = None) -> Any:
        return self._payload

    async def text(self) -> str:
        return self._text


def _mock_session(responses: list[_FakeResp]) -> Any:
    queue = list(responses)
    session = MagicMock()

    def _next(*args: Any, **kwargs: Any) -> _FakeResp:
        return queue.pop(0) if len(queue) > 1 else queue[0]

    session.request = MagicMock(side_effect=_next)
    session.get = MagicMock(side_effect=_next)
    session.post = MagicMock(side_effect=_next)
    return session


def test_multimedia_registry_and_eiscp_packet() -> None:
    multimedia_keys = (
        "onkyo", "denon", "sonos", "devialet", "yamaha", "pjlink", "lg_webos", "sony_bravia",
        "wiim", "bluos", "kef", "focal_naim", "bose", "bang_olufsen", "philips_tv", "roku", "kodi",
        "cambridge_audio", "sennheiser", "panasonic_tv", "google_cast", "spotify",
    )
    for key in multimedia_keys:
        assert key in BRANDS
        assert BRANDS[key]["group"] == "multimedia"
        assert key in ADAPTER_REGISTRY

    pkt = build_eiscp_packet("PWR01")
    assert pkt.startswith(b"ISCP")
    assert parse_eiscp_response(pkt) == "PWR01"


def test_denon_sonos_devialet_yamaha_sony_adapters() -> None:
    # 1. Denon AVR
    denon_xml = (
        "<item><Power><value>ON</value></Power>"
        "<InputFuncSelect><value>BD</value></InputFuncSelect>"
        "<Mute><value>off</value></Mute>"
        "<MasterVolume><value>-35.0</value></MasterVolume>"
        "<FriendlyName><value>Denon Salon</value></FriendlyName></item>"
    )
    denon_sess = _mock_session([_FakeResp(200, text=denon_xml), _FakeResp(200, text="OK")])
    denon = DenonAdapter(denon_sess, {"host": "192.168.1.50"}, "e_denon")
    d_devs = asyncio.run(denon.async_fetch_appliances())
    assert len(d_devs) == 1
    assert d_devs[0].category == ApplianceCategory.AVR
    assert d_devs[0].extra["volume_pct"] == 45
    assert d_devs[0].extra["source"] == "BD"
    asyncio.run(denon.async_execute_command("192.168.1.50", CMD_SET_VOLUME, {"volume_level": 0.5}))
    assert "MV50" in denon_sess.get.call_args.args[0]

    # 2. Sonos UPnP
    sonos_sess = _mock_session(
        [
            _FakeResp(200, text="<CurrentTransportState>PLAYING</CurrentTransportState>"),
            _FakeResp(200, text="<CurrentVolume>32</CurrentVolume>"),
            _FakeResp(200, text="<CurrentMute>0</CurrentMute>"),
            _FakeResp(200, text="OK"),
        ]
    )
    sonos = SonosAdapter(sonos_sess, {"host": "192.168.1.51"}, "e_sonos")
    s_devs = asyncio.run(sonos.async_fetch_appliances())
    assert s_devs[0].category == ApplianceCategory.AUDIO
    assert s_devs[0].state == "running"
    assert s_devs[0].extra["volume_pct"] == 32
    asyncio.run(sonos.async_execute_command("192.168.1.51", CMD_PAUSE))

    # 3. Devialet IP Control
    dev_sess = _mock_session(
        [
            _FakeResp(200, {"deviceId": "dev-1", "model": "Phantom I", "deviceName": "Phantom Salon"}),
            _FakeResp(200, {"volume": 48}),
            _FakeResp(200, {"playingState": "playing", "muteState": "unmuted", "source": {"type": "airplay2"}}),
            _FakeResp(200, {"sources": [{"type": "airplay2"}, {"type": "optical"}]}),
            _FakeResp(200, {}),
        ]
    )
    devialet = DevialetAdapter(dev_sess, {"host": "192.168.1.52"}, "e_devialet")
    dv_devs = asyncio.run(devialet.async_fetch_appliances())
    assert dv_devs[0].category == ApplianceCategory.AUDIO
    assert dv_devs[0].extra["volume_pct"] == 48
    assert dv_devs[0].name == "Phantom Salon"
    asyncio.run(devialet.async_execute_command("dev-1", CMD_SET_MUTE, {"muted": True}))

    # 4. Yamaha MusicCast
    yam_sess = _mock_session(
        [
            _FakeResp(200, {"device_id": "ym-1", "model_name": "RX-V6A", "network_name": "Yamaha Salon"}),
            _FakeResp(200, {"power": "on", "volume": 80, "max_volume": 160, "mute": False, "input": "hdmi1"}),
            _FakeResp(200, {"response_code": 0}),
        ]
    )
    yam = YamahaAdapter(yam_sess, {"host": "192.168.1.53"}, "e_yam")
    y_devs = asyncio.run(yam.async_fetch_appliances())
    assert y_devs[0].category == ApplianceCategory.AVR
    assert y_devs[0].extra["volume_pct"] == 50
    asyncio.run(yam.async_execute_command("ym-1", CMD_SELECT_SOURCE, {"source": "hdmi2"}))

    # 5. Sony Bravia TV
    sony_sess = _mock_session(
        [
            _FakeResp(200, {"result": [{"status": "active"}]}),
            _FakeResp(200, {"result": [[{"target": "speaker", "volume": 28, "mute": False}]]}),
            _FakeResp(200, {"result": []}),
        ]
    )
    sony = SonyBraviaAdapter(sony_sess, {"host": "192.168.1.54", "api_key": "1234"}, "e_sony")
    tv_devs = asyncio.run(sony.async_fetch_appliances())
    assert tv_devs[0].category == ApplianceCategory.TV
    assert tv_devs[0].category in MULTIMEDIA_CATEGORIES
    assert tv_devs[0].extra["volume_pct"] == 28
    asyncio.run(sony.async_execute_command("192.168.1.54", CMD_POWER_ON))
    assert sony_sess.post.call_args.kwargs["headers"]["X-Auth-PSK"] == "1234"


def test_extended_multimedia_adapters_from_apks() -> None:
    # 1. WiiM / LinkPlay
    wiim_sess = _mock_session(
        [
            _FakeResp(200, text='{"DeviceName":"WiiM Pro","project":"WiiM Pro","uuid":"w-1"}'),
            _FakeResp(200, text='{"vol":"62","mute":"0","status":"play","mode":"wifi"}'),
            _FakeResp(200, text="OK"),
        ]
    )
    wiim = WiimAdapter(wiim_sess, {"host": "192.168.1.60"}, "e_wiim")
    w_devs = asyncio.run(wiim.async_fetch_appliances())
    assert w_devs[0].category == ApplianceCategory.AUDIO
    assert w_devs[0].extra["volume_pct"] == 62
    asyncio.run(wiim.async_execute_command("w-1", CMD_SET_OPTION, {"option": "eq_enabled", "value": "on"}))
    assert "EQSetStat:1" in wiim_sess.get.call_args.args[0]

    # 2. BluOS (Bluesound / NAD)
    bluos_sess = _mock_session(
        [
            _FakeResp(200, text='<SyncStatus name="Node Salon" modelName="NODE N130"/>'),
            _FakeResp(200, text="<status><state>play</state><volume>41</volume><mute>0</mute><service>Qobuz</service></status>"),
            _FakeResp(200, text="OK"),
        ]
    )
    bluos = BluosAdapter(bluos_sess, {"host": "192.168.1.61"}, "e_bluos")
    b_devs = asyncio.run(bluos.async_fetch_appliances())
    assert b_devs[0].name == "Node Salon"
    assert b_devs[0].extra["volume_pct"] == 41
    asyncio.run(bluos.async_execute_command("192.168.1.61", CMD_SET_VOLUME, {"volume_pct": 55}))

    # 3. KEF Connect + DSP options
    kef_sess = _mock_session(
        [
            _FakeResp(200, [{"type": "i32_", "i32_": 44}]),
            _FakeResp(200, [{"type": "kefPhysicalSource", "kefPhysicalSource": "wifi"}]),
            _FakeResp(200, {}),
        ]
    )
    kef = KefAdapter(kef_sess, {"host": "192.168.1.62"}, "e_kef")
    k_devs = asyncio.run(kef.async_fetch_appliances())
    assert k_devs[0].extra["volume_pct"] == 44
    asyncio.run(kef.async_execute_command("192.168.1.62", CMD_SET_OPTION, {"option": "desk_mode", "value": "on"}))
    assert kef_sess.post.call_args.kwargs["json"]["path"] == "settings:/kef/dsp/deskMode"

    # 4. Focal & Naim
    naim_sess = _mock_session(
        [
            _FakeResp(200, {"udn": "n-1", "model": "Uniti Atom", "name": "Naim Salon"}),
            _FakeResp(200, {"volume": 38, "mute": 0}),
            _FakeResp(200, {"transportState": "playing", "sourceName": "TIDAL"}),
            _FakeResp(200, {}),
        ]
    )
    naim = FocalNaimAdapter(naim_sess, {"host": "192.168.1.63"}, "e_naim")
    n_devs = asyncio.run(naim.async_fetch_appliances())
    assert n_devs[0].name == "Naim Salon"
    assert n_devs[0].extra["volume_pct"] == 38

    # 5. Bose SoundTouch
    bose_sess = _mock_session(
        [
            _FakeResp(200, text="<info><name>Bose Salon</name><type>SoundTouch 30</type></info>"),
            _FakeResp(200, text='<nowPlaying source="SPOTIFY"><playStatus>PLAY_STATE</playStatus></nowPlaying>'),
            _FakeResp(200, text="<volume><actualvolume>27</actualvolume><muteenabled>false</muteenabled></volume>"),
            _FakeResp(200, text="OK"),
        ]
    )
    bose = BoseAdapter(bose_sess, {"host": "192.168.1.64"}, "e_bose")
    bo_devs = asyncio.run(bose.async_fetch_appliances())
    assert bo_devs[0].extra["volume_pct"] == 27

    # 6. Bang & Olufsen
    bo_sess = _mock_session([_FakeResp(200, {"speaker": {"level": 33, "muted": False}}), _FakeResp(200, {})])
    bo = BangOlufsenAdapter(bo_sess, {"host": "192.168.1.65"}, "e_bo")
    assert asyncio.run(bo.async_fetch_appliances())[0].extra["volume_pct"] == 33

    # 7. Philips TV + Ambilight
    ph_sess = _mock_session(
        [
            _FakeResp(200, {"powerstate": "On"}),
            _FakeResp(200, {"current": 30, "max": 60, "muted": False}),
            _FakeResp(200, {"power": "On"}),
            _FakeResp(200, {}),
        ]
    )
    ph = PhilipsTvAdapter(ph_sess, {"host": "192.168.1.66"}, "e_ph")
    ph_devs = asyncio.run(ph.async_fetch_appliances())
    assert ph_devs[0].category == ApplianceCategory.TV
    assert ph_devs[0].extra["volume_pct"] == 50
    assert ph_devs[0].extra["ambilight"] == "on"
    asyncio.run(ph.async_execute_command("192.168.1.66", CMD_SET_OPTION, {"option": "ambilight", "value": "off"}))

    # 8. Roku ECP
    roku_sess = _mock_session(
        [
            _FakeResp(200, text="<device-info><user-device-name>Roku Ultra</user-device-name><power-mode>PowerOn</power-mode></device-info>"),
            _FakeResp(200, text="<active-app><app>Netflix</app></active-app>"),
            _FakeResp(200, text=""),
        ]
    )
    roku = RokuAdapter(roku_sess, {"host": "192.168.1.67"}, "e_roku")
    rk_devs = asyncio.run(roku.async_fetch_appliances())
    assert rk_devs[0].program_name == "Netflix"

    # 9. Kodi JSON-RPC
    kodi_sess = _mock_session(
        [
            _FakeResp(200, {"result": {"name": "Kodi", "volume": 85, "muted": False}}),
            _FakeResp(200, {"result": [{"playerid": 1, "type": "video"}]}),
            _FakeResp(200, {"result": "OK"}),
        ]
    )
    kodi = KodiAdapter(kodi_sess, {"host": "192.168.1.68"}, "e_kodi")
    kd_devs = asyncio.run(kodi.async_fetch_appliances())
    assert kd_devs[0].state == "running"
    assert kd_devs[0].extra["volume_pct"] == 85
    asyncio.run(kodi.async_execute_command("192.168.1.68", CMD_SET_VOLUME, {"volume_pct": 70}))


def test_more_multimedia_adapters_batch2() -> None:
    # 1. Sennheiser AMBEO
    sen_sess = _mock_session(
        [
            _FakeResp(200, [{"type": "i32_", "i32_": 52}]),
            _FakeResp(200, [{"type": "bool_", "bool_": False}]),
            _FakeResp(200, {}),
        ]
    )
    sen = SennheiserAdapter(sen_sess, {"host": "192.168.1.70"}, "e_sen")
    s_devs = asyncio.run(sen.async_fetch_appliances())
    assert s_devs[0].extra["volume_pct"] == 52
    asyncio.run(sen.async_execute_command("192.168.1.70", CMD_SET_OPTION, {"option": "ambeo_mode", "value": "on"}))
    assert sen_sess.post.call_args.kwargs["json"]["path"] == "settings:/espresso/ambeoMode"

    # 2. Panasonic Viera TV (NRC SOAP)
    pan_sess = _mock_session(
        [
            _FakeResp(200, text="<CurrentVolume>29</CurrentVolume>"),
            _FakeResp(200, text="<CurrentMute>0</CurrentMute>"),
            _FakeResp(200, text="OK"),
        ]
    )
    pan = PanasonicTvAdapter(pan_sess, {"host": "192.168.1.71"}, "e_pan")
    p_devs = asyncio.run(pan.async_fetch_appliances())
    assert p_devs[0].category == ApplianceCategory.TV
    assert p_devs[0].extra["volume_pct"] == 29
    asyncio.run(pan.async_execute_command("192.168.1.71", CMD_SELECT_SOURCE, {"source": "HDMI 2"}))
    assert "NRC_HDMI2-ONOFF" in pan_sess.post.call_args.kwargs["data"]

    # 3. Google Cast / Google TV / Harman Kardon
    cast_sess = _mock_session([_FakeResp(200, {"name": "Shield Salon", "model_name": "NVIDIA SHIELD Android TV", "ssdp_udn": "cast-1"})])
    cast = GoogleCastAdapter(cast_sess, {"host": "192.168.1.72"}, "e_cast")
    c_devs = asyncio.run(cast.async_fetch_appliances())
    assert c_devs[0].category == ApplianceCategory.TV
    assert c_devs[0].name == "Shield Salon"

    # 4. Spotify Connect
    sp_sess = _mock_session(
        [
            _FakeResp(200, {"devices": [{"id": "sp-1", "name": "Harman Kardon Citation", "type": "Speaker", "volume_percent": 60, "is_active": True}]}),
            _FakeResp(204),
        ]
    )
    sp = SpotifyConnectAdapter(sp_sess, {"token": "sp-tok"}, "e_sp")
    sp_devs = asyncio.run(sp.async_fetch_appliances())
    assert sp_devs[0].category == ApplianceCategory.AUDIO
    assert sp_devs[0].extra["volume_pct"] == 60
    asyncio.run(sp.async_execute_command("sp-1", CMD_SET_VOLUME, {"volume_pct": 45}))
    assert "volume_percent=45" in sp_sess.request.call_args.args[1]

    # 5. Cambridge Audio SMOIP class check
    ca = CambridgeAudioAdapter(_mock_session([]), {"host": "192.168.1.73"}, "e_ca")
    assert ca.brand_key == "cambridge_audio"


def test_volume_safety_and_eiscp_framing() -> None:
    """Prevent volume blasts: _vol_pct(1% != 100%), eISCP multi-chunk NRI, safe default volmax=80, step cmds."""
    from custom_components.domolink_electromenager.adapters.multimedia import (
        _vol_pct,
        build_eiscp_packet,
        extract_eiscp_frames,
        parse_onkyo_nri_xml,
    )
    from custom_components.domolink_electromenager.const import (
        CMD_VOLUME_DOWN,
        CMD_VOLUME_UP,
    )

    # 1. volume_pct=1 MUST be 1%, NEVER 100%!
    assert _vol_pct({"volume_pct": 1}) == 1
    assert _vol_pct({"volume_pct": 25}) == 25
    assert _vol_pct({"volume_level": 0.25}) == 25
    assert _vol_pct({"volume_level": 1.0}) == 100
    assert _vol_pct({"volume": 0.25}) == 25
    assert _vol_pct({"volume": 1}) == 1
    assert _vol_pct({"volume_pct": 25, "volume_level": 0.25}) == 25

    # 2. Default Onkyo volmax when NRI fails MUST be conservative 80 (never 200)
    fallback_profile = parse_onkyo_nri_xml("")
    assert fallback_profile["main_volmax"] == 80
    assert fallback_profile["zone2_volmax"] == 80

    # 3. Multi-chunk 25 KB NRI XML frame must NOT be truncated mid-stream
    big_xml = "<response><device><model>TX-NR656</model><zonelist><zone id='1' value='1' volmax='82'/></zonelist>" + (" " * 20000) + "</device></response>"
    pkt = build_eiscp_packet(f"NRI{big_xml}")
    part1, part2 = pkt[:8192], pkt[8192:]
    frames1, rem1 = extract_eiscp_frames(part1)
    assert frames1 == []
    assert len(rem1) == len(part1)
    frames2, rem2 = extract_eiscp_frames(rem1 + part2)
    assert len(frames2) == 1
    assert rem2 == b""
    parsed = parse_onkyo_nri_xml(frames2[0][3:])
    assert parsed["main_volmax"] == 82
    assert "TX-NR656" in parsed["model"]

    # 4. Onkyo native volume_up / volume_down & safe 25% scaling on 80-max amp
    onkyo = OnkyoAdapter(_mock_session([]), {"host": "192.168.1.21"}, "e_onkyo")
    sent: list[str] = []

    async def _fake_cmd(cmd: str, expect_reply: bool = True):
        sent.append(cmd)
        return None

    onkyo._eiscp_command = _fake_cmd  # type: ignore[method-assign]
    asyncio.run(onkyo.async_execute_command("192.168.1.21", CMD_SET_VOLUME, {"volume_pct": 25}))
    asyncio.run(onkyo.async_execute_command("192.168.1.21", CMD_VOLUME_UP))
    asyncio.run(onkyo.async_execute_command("192.168.1.21", CMD_VOLUME_DOWN))
    assert sent == ["MVL14", "MVLUP", "MVLDOWN"]  # 25% of 80 = 20 = 0x14 (not 0x32!)

    # 5. Denon & Yamaha native volume_up / volume_down
    denon_sess = _mock_session([_FakeResp(200, "OK"), _FakeResp(200, "OK")])
    denon = DenonAdapter(denon_sess, {"host": "192.168.1.144"}, "e_denon")
    asyncio.run(denon.async_execute_command("192.168.1.144", CMD_VOLUME_UP))
    asyncio.run(denon.async_execute_command("192.168.1.144", CMD_VOLUME_DOWN))
    assert denon_sess.get.call_args_list[0].args[0].endswith("?MVUP")
    assert denon_sess.get.call_args_list[1].args[0].endswith("?MVDOWN")

    yam_sess = _mock_session([_FakeResp(200, {"response_code": 0}), _FakeResp(200, {"response_code": 0})])
    yam = YamahaAdapter(yam_sess, {"host": "192.168.1.50"}, "e_yam")
    asyncio.run(yam.async_execute_command("192.168.1.50", CMD_VOLUME_UP))
    asyncio.run(yam.async_execute_command("192.168.1.50", CMD_VOLUME_DOWN))
    assert yam_sess.get.call_args_list[0].args[0].endswith("/main/setVolume?volume=up")
    assert yam_sess.get.call_args_list[1].args[0].endswith("/main/setVolume?volume=down")


def test_v160_full_endpoints_coverage() -> None:
    """Verify v1.6.0 adapters (HEOS, Samsung Tizen, Apple TV, Fire TV, JBL, HK, Marshall) & Sonos topology."""
    from custom_components.domolink_electromenager.adapters import ADAPTER_REGISTRY
    from custom_components.domolink_electromenager.adapters.multimedia_more import (
        AppleTvAdapter,
        FireTvAdapter,
        HarmanKardonAdapter,
        HeosAdapter,
        JblOneAdapter,
        MarshallAdapter,
        SamsungTizenAdapter,
    )
    from custom_components.domolink_electromenager.const import (
        BRANDS,
        CMD_SEND_KEY,
        CMD_SET_MUTE,
        CMD_VOLUME_DOWN,
        CMD_VOLUME_UP,
    )

    # All 7 new brands registered in BRANDS & ADAPTER_REGISTRY
    for bk in ("heos", "samsung_tizen", "apple_tv", "fire_tv", "jbl", "harman_kardon", "marshall"):
        assert bk in BRANDS
        assert bk in ADAPTER_REGISTRY

    # 1. HEOS CLI TCP 1255
    heos = HeosAdapter(_mock_session([]), {"host": "192.168.1.144"}, "e_heos")
    heos_calls: list[str] = []

    async def _fake_heos(uri: str):
        heos_calls.append(uri)
        if "get_players" in uri:
            return {"payload": [{"pid": 101, "name": "Salon AVR", "model": "Denon AVC-S660H"}]}
        if "get_groups" in uri:
            return {"payload": [{"name": "Salon + Cuisine", "gid": 1}]}
        if "get_play_state" in uri:
            return {"heos": {"message": "pid=101&state=play"}}
        if "get_volume" in uri:
            return {"heos": {"message": "pid=101&level=32"}}
        if "get_mute" in uri:
            return {"heos": {"message": "pid=101&state=off"}}
        if "get_now_playing_media" in uri:
            return {"payload": {"song": "Bohemian Rhapsody", "artist": "Queen"}}
        return {"heos": {"result": "success"}}

    heos._heos_cmd = _fake_heos  # type: ignore[method-assign]
    heos_devs = asyncio.run(heos.async_fetch_appliances())
    assert len(heos_devs) == 1
    assert heos_devs[0].category == ApplianceCategory.AVR
    assert heos_devs[0].extra["volume_pct"] == 32
    assert heos_devs[0].extra["zone_groups"] == ["Salon + Cuisine"]
    asyncio.run(heos.async_execute_command("101", CMD_VOLUME_UP))
    asyncio.run(heos.async_execute_command("101", CMD_SET_VOLUME, {"volume_pct": 25}))
    asyncio.run(heos.async_execute_command("101", CMD_SET_MUTE, {"muted": True}))
    assert any("volume_up?pid=101" in c for c in heos_calls)
    assert any("set_volume?pid=101&level=25" in c for c in heos_calls)
    assert any("set_mute?pid=101&state=on" in c for c in heos_calls)

    # 2. Samsung Tizen local HTTP + WS
    tizen_sess = _mock_session([_FakeResp(200, {"device": {"id": "uuid:sam1", "name": "TV Salon QLED", "modelName": "QE65Q80B", "PowerState": "on"}})])
    tizen = SamsungTizenAdapter(tizen_sess, {"host": "192.168.1.80"}, "e_tizen")
    ws_keys: list[str] = []

    async def _fake_ws(code: str):
        ws_keys.append(code)

    tizen._send_ws_key = _fake_ws  # type: ignore[method-assign]
    tizen_devs = asyncio.run(tizen.async_fetch_appliances())
    assert tizen_devs[0].name == "TV Salon QLED"
    asyncio.run(tizen.async_execute_command("uuid:sam1", CMD_VOLUME_UP))
    asyncio.run(tizen.async_execute_command("uuid:sam1", CMD_VOLUME_DOWN))
    asyncio.run(tizen.async_execute_command("uuid:sam1", CMD_SEND_KEY, {"key": "home"}))
    assert ws_keys == ["KEY_VOLUP", "KEY_VOLDOWN", "KEY_HOME"]

    # 3. Apple TV AirPlay HTTP
    atv_sess = _mock_session([
        _FakeResp(200, text="<plist><dict><key>name</key><string>Apple TV Salon</string><key>model</key><string>AppleTV14,1</string></dict></plist>"),
        _FakeResp(200, text="OK"),
    ])
    atv = AppleTvAdapter(atv_sess, {"host": "192.168.1.90"}, "e_atv")
    atv_devs = asyncio.run(atv.async_fetch_appliances())
    assert atv_devs[0].name == "Apple TV Salon"
    asyncio.run(atv.async_execute_command("192.168.1.90", CMD_SET_VOLUME, {"volume_pct": 40}))
    assert "/volume?value=0.4" in atv_sess.request.call_args.args[1]

    # 4. Fire TV DIAL
    ftv_sess = _mock_session([_FakeResp(200, "<service/>")])
    ftv = FireTvAdapter(ftv_sess, {"host": "192.168.1.91"}, "e_ftv")
    ftv_devs = asyncio.run(ftv.async_fetch_appliances())
    assert ftv_devs[0].brand == "fire_tv"

    # 5. JBL One, Harman Kardon, Marshall dedicated brand adapters
    assert JblOneAdapter(_mock_session([]), {"host": "192.168.1.92"}, "e_jbl").brand_key == "jbl"
    assert HarmanKardonAdapter(_mock_session([]), {"host": "192.168.1.93"}, "e_hk").brand_key == "harman_kardon"
    assert MarshallAdapter(_mock_session([]), {"host": "192.168.1.94"}, "e_ma").brand_key == "marshall"


def test_tcl_android_tv_remote_v2():
    """Verify TclTvAdapter Android TV Remote v2 pairing, state, and commands (credit: Patrick GERARD)."""
    from custom_components.domolink_electromenager.adapters.multimedia_more import TclTvAdapter
    from custom_components.domolink_electromenager.const import (
        CMD_POWER_OFF,
        CMD_SELECT_SOURCE,
        CMD_SEND_KEY,
        CMD_SET_MUTE,
        CONF_TV_CERTFILE,
        CONF_TV_KEYFILE,
        CONF_TV_PROTOCOL,
        TV_PROTOCOL_ANDROID,
    )

    class _FakeCannotConnect(Exception):
        pass

    class _FakeConnectionClosed(Exception):
        pass

    class _FakeInvalidAuth(Exception):
        pass

    class _FakeRemote:
        def __init__(self, name, cert, key, host):
            self.name = name
            self.cert = cert
            self.key = key
            self.host = host
            self.is_on = True
            self.current_app = "com.netflix.ninja"
            self.device_info = {"model": "TCL 55C845"}
            self.volume_info = {"level": 12, "max": 100, "muted": False}
            self.sent_keys = []
            self.launched_apps = []
            self.disconnected = False

        async def async_generate_cert_if_missing(self):
            return None

        async def async_start_pairing(self):
            return None

        async def async_finish_pairing(self, code):
            if code != "A1B2C3":
                raise _FakeInvalidAuth("bad code")

        async def async_connect(self):
            return None

        def disconnect(self):
            self.disconnected = True

        def add_is_available_updated_callback(self, cb):
            pass

        def add_is_on_updated_callback(self, cb):
            pass

        def add_current_app_updated_callback(self, cb):
            pass

        def add_volume_info_updated_callback(self, cb):
            pass

        def keep_reconnecting(self, cb):
            pass

        def send_key_command(self, key):
            self.sent_keys.append(key)

        def send_launch_app_command(self, pkg):
            self.launched_apps.append(pkg)

    class _FakeAtvLib:
        AndroidTVRemote = _FakeRemote
        CannotConnect = _FakeCannotConnect
        ConnectionClosed = _FakeConnectionClosed
        InvalidAuth = _FakeInvalidAuth

    async def _run():
        cfg = {
            "host": "192.168.1.100",
            CONF_TV_PROTOCOL: TV_PROTOCOL_ANDROID,
            CONF_TV_CERTFILE: "/tmp/cert.pem",
            CONF_TV_KEYFILE: "/tmp/key.pem",
        }
        adapter = TclTvAdapter(_mock_session([]), cfg, "e_tcl")
        adapter._atv_lib = _FakeAtvLib

        # Pairing flow
        await adapter.async_start_pairing()
        persisted = await adapter.async_finish_pairing("A1 B2 C3")
        assert persisted[CONF_TV_PROTOCOL] == TV_PROTOCOL_ANDROID
        await adapter.async_close()

        # Fetch state
        devs = await adapter.async_fetch_appliances()
        assert len(devs) == 1
        d = devs[0]
        assert d.online is True
        assert d.is_on is True
        assert d.model == "TCL 55C845"
        assert d.program_name == "Netflix"
        assert d.extra["volume_pct"] == 12

        # Commands
        await adapter.async_execute_command(d.native_id, CMD_SEND_KEY, {"key": "home"})
        await adapter.async_execute_command(d.native_id, CMD_SELECT_SOURCE, {"source": "YouTube"})
        await adapter.async_execute_command(d.native_id, CMD_SELECT_SOURCE, {"source": "HDMI 1"})
        await adapter.async_execute_command(d.native_id, CMD_SET_MUTE, {"muted": True})
        await adapter.async_execute_command(d.native_id, CMD_POWER_OFF, {})
        assert adapter._remote.sent_keys == ["HOME", "TV_INPUT_HDMI_1", "VOLUME_MUTE", "POWER"]
        assert adapter._remote.launched_apps == ["com.google.android.youtube.tv"]
        await adapter.async_close()
        assert adapter._remote is None

    asyncio.run(_run())


def test_denon_deviceinfo_model_and_friendly_name():
    """Verify DenonAdapter reads real ModelName and FriendlyName from Deviceinfo.xml / AppCommand."""
    from custom_components.domolink_electromenager.adapters.multimedia import DenonAdapter

    deviceinfo_xml = "<Device_Info><ModelName>*AVR-X2800H</ModelName><FriendlyName>Denon Salon</FriendlyName></Device_Info>"
    appcmd_xml = (
        "<rx>"
        "<cmd id='1'><zone1>ON</zone1></cmd>"
        "<cmd id='2'><zone1><source>BD</source></zone1></cmd>"
        "<cmd id='3'><zone1><dispvalue>-35.0</dispvalue></zone1></cmd>"
        "<cmd id='4'><zone1><mute>off</mute></zone1></cmd>"
        "<cmd id='5'><surround>DOLBY SURROUND</surround></cmd>"
        "<cmd id='6'><name>Denon Salon</name></cmd>"
        "</rx>"
    )
    sess = _mock_session([
        _FakeResp(200, text=appcmd_xml),
        _FakeResp(200, text=deviceinfo_xml),
    ])
    adapter = DenonAdapter(sess, {"host": "192.168.1.150", "port": 8080}, "e_denon")
    devs = asyncio.run(adapter.async_fetch_appliances())
    assert len(devs) == 1
    assert devs[0].model == "AVR-X2800H"
    assert devs[0].name == "Denon Salon"
    assert devs[0].extra["volume_pct"] == 45


