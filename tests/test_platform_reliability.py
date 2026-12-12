"""Platform reliability tests: Bilibili HTTP status handling, error codes, short links."""
import sys
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch):
    # Avoid real 1s/2s/4s waits in tests.
    monkeypatch.setattr(extract, 'wait_exponential', lambda **kwargs: (lambda *a, **kw: 0))
    extract.set_bili_cookies(
        sessdata=None, bili_jct=None, dedeuserid=None, dedeuserid_ckmd5=None
    )
    extract._WBI_MIXIN_KEY_CACHE.update({'key': None, 'expires_at': 0})
    extract.set_wbi_enabled(False)
    yield


class _Resp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload if payload is not None else {}
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(response=self)

    def json(self):
        return self._payload


def test_http_412_retries_three_times_then_raises(monkeypatch):
    calls = []

    def fake_get(*a, **k):
        calls.append(1)
        return _Resp(412)

    monkeypatch.setattr(extract.requests, 'get', fake_get)
    with pytest.raises(extract.BilibiliRiskControlError):
        extract._bili_get('https://api.bilibili.com/x/test', params={})
    assert len(calls) == 3


def test_http_412_recovers_on_second_attempt(monkeypatch):
    calls = []

    def fake_get(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            return _Resp(412)
        return _Resp(200, {'code': 0, 'data': {'ok': True}})

    monkeypatch.setattr(extract.requests, 'get', fake_get)
    result = extract._bili_get('https://api.bilibili.com/x/test', params={})
    assert result['code'] == 0
    assert len(calls) == 2


@pytest.mark.parametrize('status', [429, 500, 502, 503, 504])
def test_transient_http_status_retries_then_succeeds(monkeypatch, status):
    calls = []

    def fake_get(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            return _Resp(status, headers={'Retry-After': '1'})
        return _Resp(200, {'code': 0, 'data': {'ok': True}})

    monkeypatch.setattr(extract.requests, 'get', fake_get)
    result = extract._bili_get('https://api.bilibili.com/x/test', params={})
    assert result['code'] == 0
    assert len(calls) == 2


def test_non_retryable_http_404_fails_once(monkeypatch):
    calls = []

    def fake_get(*a, **k):
        calls.append(1)
        return _Resp(404)

    monkeypatch.setattr(extract.requests, 'get', fake_get)
    with pytest.raises(requests.HTTPError):
        extract._bili_get('https://api.bilibili.com/x/test', params={})
    assert len(calls) == 1


def test_connection_error_retries_then_succeeds(monkeypatch):
    calls = []

    def fake_get(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError('temporary')
        return _Resp(200, {'code': 0, 'data': {'ok': True}})

    monkeypatch.setattr(extract.requests, 'get', fake_get)
    result = extract._bili_get('https://api.bilibili.com/x/test', params={})
    assert result['code'] == 0
    assert len(calls) == 2


def test_extract_wraps_risk_error(monkeypatch):
    monkeypatch.setattr(extract, 'validate_url', lambda url: url)
    monkeypatch.setattr(extract, 'detect_source', lambda link: 'bilibili')
    monkeypatch.setattr(
        extract, 'extract_bilibili',
        lambda link: (_ for _ in ()).throw(extract.BilibiliRiskControlError(-412, 'blocked')),
    )
    with pytest.raises(extract.SourceError) as exc:
        extract.extract('https://www.bilibili.com/video/BV1xx')
    assert exc.value.code == 'E_RISK'
    assert exc.value.source == 'bilibili'


def test_extract_wraps_transient_error(monkeypatch):
    monkeypatch.setattr(extract, 'validate_url', lambda url: url)
    monkeypatch.setattr(extract, 'detect_source', lambda link: 'bilibili')
    monkeypatch.setattr(
        extract, 'extract_bilibili',
        lambda link: (_ for _ in ()).throw(extract.BilibiliTransientError(503, 'busy')),
    )
    with pytest.raises(extract.SourceError) as exc:
        extract.extract('https://www.bilibili.com/video/BV1xx')
    assert exc.value.code == 'E_TRANSIENT'


def test_extract_wraps_network_error(monkeypatch):
    monkeypatch.setattr(extract, 'validate_url', lambda url: url)
    monkeypatch.setattr(extract, 'detect_source', lambda link: 'bilibili')
    monkeypatch.setattr(
        extract, 'extract_bilibili',
        lambda link: (_ for _ in ()).throw(requests.ConnectionError('offline')),
    )
    with pytest.raises(extract.SourceError) as exc:
        extract.extract('https://www.bilibili.com/video/BV1xx')
    assert exc.value.code == 'E_NETWORK'


def test_resolve_bvid_uses_safe_request(monkeypatch):
    class R:
        url = 'https://www.bilibili.com/video/BV1ukCvzCErt'

    called = []
    monkeypatch.setattr(extract, 'safe_request', lambda *a, **k: called.append((a, k)) or R())
    assert extract.resolve_bvid('https://b23.tv/abc') == 'BV1ukCvzCErt'
    assert called


def test_resolve_douyin_uses_safe_request(monkeypatch):
    class R:
        url = 'https://www.douyin.com/video/1234567890123456789'

    called = []
    monkeypatch.setattr(extract, 'safe_request', lambda *a, **k: called.append((a, k)) or R())
    parsed = extract.resolve_douyin_url('https://v.douyin.com/abc')
    assert parsed['video_id'] == '1234567890123456789'
    assert called
