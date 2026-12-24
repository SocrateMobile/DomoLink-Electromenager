"""Unit tests for v1.3.0 authentication fixes (ConnectLife, Dreame/MOVA, Home Connect, SmartThings)."""
from __future__ import annotations

import asyncio
import hashlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.domolink_electromenager.adapters import create_adapter
from custom_components.domolink_electromenager.adapters.base import AdapterAuthError
from custom_components.domolink_electromenager.adapters.connectlife import (
    CONNECTLIFE_GIGYA_API_KEY,
    CONNECTLIFE_GIGYA_JWT_URL,
    CONNECTLIFE_GIGYA_URL,
    CONNECTLIFE_OAUTH_AUTHORIZE_URL,
    CONNECTLIFE_OAUTH_TOKEN_URL,
    ConnectLifeAdapter,
)
from custom_components.domolink_electromenager.adapters.dreame import (
    DREAME_BASIC_AUTH,
    DREAME_PASSWORD_SALT,
    MOVA_BASIC_AUTH,
    DreameAdapter,
    MovaAdapter,
)
from custom_components.domolink_electromenager.adapters.home_connect import (
    HomeConnectAdapter,
)
from custom_components.domolink_electromenager.adapters.smartthings import (
    SmartThingsAdapter,
)


def _mock_resp(status: int, json_data: dict):
    resp = MagicMock()
    resp.status = status
    resp.json = AsyncMock(return_value=json_data)
    resp.text = AsyncMock(return_value=str(json_data))
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=resp)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


def test_connectlife_full_gigya_jwt_oauth_flow() -> None:
    calls: list[tuple[str, str, dict]] = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        if url == CONNECTLIFE_GIGYA_URL:
            assert kwargs["data"]["APIKey"] == CONNECTLIFE_GIGYA_API_KEY
            return _mock_resp(200, {"errorCode": 0, "UID": "uid123", "sessionInfo": {"cookieValue": "ck_abc"}})
        if url == CONNECTLIFE_GIGYA_JWT_URL:
            return _mock_resp(200, {"id_token": "jwt_xyz"})
        if url == CONNECTLIFE_OAUTH_AUTHORIZE_URL:
            return _mock_resp(200, {"code": "auth_code_1"})
        if url == CONNECTLIFE_OAUTH_TOKEN_URL:
            return _mock_resp(200, {"access_token": "cl_access", "refresh_token": "cl_refresh"})
        raise AssertionError(f"Unexpected URL: {url}")

    session = MagicMock()
    session.request = MagicMock(side_effect=fake_request)
    adapter = ConnectLifeAdapter(session, {"username": "u@ex.fr", "password": "pw"}, "config_flow")
    res = asyncio.run(adapter.async_authenticate())
    assert res == {"token": "cl_access", "refresh_token": "cl_refresh"}
    assert len(calls) == 4


def test_dreame_and_mova_salted_md5_and_headers() -> None:
    expected_md5 = hashlib.md5(("secretpw" + DREAME_PASSWORD_SALT).encode("utf-8")).hexdigest()

    for brand, cls, expected_basic, expected_tenant, expected_host in (
        ("dreame", DreameAdapter, DREAME_BASIC_AUTH, "000000", "eu.iot.dreame.tech"),
        ("mova", MovaAdapter, MOVA_BASIC_AUTH, "000002", "eu.iot.mova-tech.com"),
    ):
        captured: dict = {}

        def fake_post(url, **kwargs):
            captured["url"] = url
            captured["headers"] = kwargs.get("headers")
            captured["data"] = kwargs.get("data")
            return _mock_resp(200, {"access_token": "tok_1", "refresh_token": "ref_1", "tenant_id": expected_tenant})

        session = MagicMock()
        session.post = MagicMock(side_effect=fake_post)
        adapter = create_adapter(brand, session, {"username": "user@ex.fr", "password": "secretpw", "region": "eu"}, "config_flow")
        assert isinstance(adapter, cls)
        res = asyncio.run(adapter.async_authenticate())
        assert res == {"token": "tok_1", "refresh_token": "ref_1"}
        assert expected_host in captured["url"]
        assert captured["headers"]["Authorization"] == expected_basic
        assert captured["headers"]["Tenant-Id"] == expected_tenant
        assert expected_md5 in captured["data"]


def test_home_connect_device_flow() -> None:
    def fake_request(method, url, **kwargs):
        if "device_authorization" in url:
            return _mock_resp(200, {
                "device_code": "dev_123",
                "user_code": "ABCD-1234",
                "verification_uri": "https://api.home-connect.com/security/oauth/device_verification",
            })
        if "/oauth/token" in url:
            return _mock_resp(200, {"access_token": "hc_tok", "refresh_token": "hc_ref"})
        raise AssertionError(url)

    session = MagicMock()
    session.request = MagicMock(side_effect=fake_request)
    adapter = HomeConnectAdapter(session, {"client_id": "cid1"}, "config_flow")
    df = asyncio.run(adapter.async_start_device_flow("cid1"))
    assert df["user_code"] == "ABCD-1234"
    res = asyncio.run(adapter.async_complete_device_flow("cid1", df["device_code"]))
    assert res == {"token": "hc_tok", "refresh_token": "hc_ref"}


def test_smartthings_validates_pat_on_config_flow() -> None:
    session = MagicMock()
    session.request = MagicMock(return_value=_mock_resp(401, {"error": "unauthorized"}))
    adapter = SmartThingsAdapter(session, {"token": "bad_pat"}, "config_flow")
    with pytest.raises(AdapterAuthError):
        asyncio.run(adapter.async_authenticate())


def test_miele_hidden_get_form_code_extraction() -> None:
    from custom_components.domolink_electromenager.adapters.miele import MieleAdapter

    html_body = (
        '<html><body><form class="hidden" method="get" action="https://www.miele.com">'
        '<input type="hidden" value="FR_AUTH_CODE_99" name="code" />'
        '<input type="hidden" name="state" value="abc" />'
        "</form></body></html>"
    )

    def fake_request(method, url, **kwargs):
        if "/oauth/auth" in url:
            resp = MagicMock()
            resp.status = 200
            resp.headers = {}
            resp.text = AsyncMock(return_value=html_body)
            cm = MagicMock()
            cm.__aenter__ = AsyncMock(return_value=resp)
            cm.__aexit__ = AsyncMock(return_value=False)
            return cm
        if "/thirdparty/token" in url:
            assert kwargs["data"]["code"] == "FR_AUTH_CODE_99"
            return _mock_resp(200, {"access_token": "miele_at", "refresh_token": "miele_rt"})
        raise AssertionError(f"Unexpected URL: {url}")

    session = MagicMock()
    session.request = MagicMock(side_effect=fake_request)
    adapter = MieleAdapter(
        session,
        {
            "client_id": "cid",
            "client_secret": "csec",
            "username": "user@ex.fr",
            "password": "pw",
            "region": "fr-FR",
        },
        "config_flow",
    )
    res = asyncio.run(adapter.async_authenticate())
    assert res == {"token": "miele_at", "refresh_token": "miele_rt"}
