"""OpenCLI B站字幕 fallback 测试（不联网）。"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402


def _completed(stdout='', returncode=0, stderr=''):
    class Proc:
        pass

    p = Proc()
    p.stdout = stdout
    p.stderr = stderr
    p.returncode = returncode
    return p


def test_parse_opencli_output_tolerates_update_notice():
    stdout = (
        'Update available: v1.8.6 -> v2.1.0\n'
        '[{"index":1,"from":"0.20s","to":"1.60s","content":"第一句"},'
        '{"index":2,"from":"1.60s","to":"3.00s","content":"第二句"}]'
    )
    items = extract._parse_opencli_subtitle_output(stdout)
    assert [i['content'] for i in items] == ['第一句', '第二句']
    assert items[0]['index'] == 1


def test_parse_opencli_output_accepts_wrapped_data():
    stdout = '{"data":[{"content":"字幕一"},{"text":"字幕二"}]}'
    items = extract._parse_opencli_subtitle_output(stdout)
    assert [i['content'] for i in items] == ['字幕一', '字幕二']


def test_fetch_opencli_subtitle_success(monkeypatch):
    monkeypatch.setenv('BILI_OPENCLI_SUBTITLE', '1')
    monkeypatch.setattr(extract, '_get_opencli_cmd', lambda: 'opencli')
    monkeypatch.setattr(
        extract.subprocess, 'run',
        lambda *a, **k: _completed(
            '[{"index":1,"from":"0.20s","to":"1.60s","content":"第一句"},'
            '{"index":2,"from":"1.60s","to":"3.00s","content":"第二句"}]'
        ),
    )
    result = extract.fetch_bili_subtitle_via_opencli('BV1ukCvzCErt')
    assert result['available'] is True
    assert result['source'] == 'opencli-auto'
    assert 'OpenCLI' in result['lan']
    assert result['full_text'] == '第一句\n第二句'
    assert len(result['items']) == 2


def test_fetch_opencli_subtitle_disabled(monkeypatch):
    monkeypatch.setenv('BILI_OPENCLI_SUBTITLE', '0')
    monkeypatch.setattr(extract, '_get_opencli_cmd', lambda: 'opencli')
    monkeypatch.setattr(
        extract.subprocess, 'run',
        lambda *a, **k: (_ for _ in ()).throw(AssertionError('should not run')),
    )
    assert extract.fetch_bili_subtitle_via_opencli('BV1ukCvzCErt') is None


def test_fetch_opencli_subtitle_failure_returns_none(monkeypatch):
    monkeypatch.setenv('BILI_OPENCLI_SUBTITLE', '1')
    monkeypatch.setattr(extract, '_get_opencli_cmd', lambda: 'opencli')
    monkeypatch.setattr(
        extract.subprocess, 'run',
        lambda *a, **k: _completed('', returncode=1, stderr='AUTH_REQUIRED'),
    )
    assert extract.fetch_bili_subtitle_via_opencli('BV1ukCvzCErt') is None


def test_official_subtitle_wins_and_skips_opencli(monkeypatch):
    monkeypatch.setattr(
        extract, '_bili_get',
        lambda *a, **k: {
            'code': 0,
            'data': {'subtitle': {'subtitles': [{'subtitle_url': '//example/sub.json', 'lan_doc': '中文（官方）'}]}},
        },
    )

    class Resp:
        def json(self):
            return {'body': [{'content': '官方字幕内容'}]}

    monkeypatch.setattr(extract.requests, 'get', lambda *a, **k: Resp())
    called = []
    monkeypatch.setattr(extract, 'fetch_bili_subtitle_via_opencli', lambda bvid: called.append(bvid))
    result = extract.fetch_bili_subtitle('BV1xx', 123)
    assert result['available'] is True
    assert result['source'] == 'bilibili-cc'
    assert result['full_text'] == '官方字幕内容'
    assert called == []


def test_no_official_subtitle_falls_back_to_opencli(monkeypatch):
    monkeypatch.setattr(
        extract, '_bili_get',
        lambda *a, **k: {'code': 0, 'data': {'subtitle': {'subtitles': []}}},
    )
    monkeypatch.setattr(
        extract, 'fetch_bili_subtitle_via_opencli',
        lambda bvid: {
            'available': True,
            'lan': 'B站自动字幕（OpenCLI）',
            'full_text': '自动字幕',
            'items': [{'content': '自动字幕'}],
            'source': 'opencli-auto',
            'note': 'OpenCLI 自动字幕',
        },
    )
    result = extract.fetch_bili_subtitle('BV1xx', 123)
    assert result['available'] is True
    assert result['source'] == 'opencli-auto'
    assert '官方字幕接口' in result['note']


def test_api_exception_falls_back_to_opencli(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError('HTTP 412')

    monkeypatch.setattr(extract, '_bili_get', boom)
    monkeypatch.setattr(
        extract, 'fetch_bili_subtitle_via_opencli',
        lambda bvid: {'available': True, 'lan': 'B站自动字幕（OpenCLI）', 'full_text': '字幕', 'source': 'opencli-auto', 'note': '自动'},
    )
    result = extract.fetch_bili_subtitle('BV1xx', 123)
    assert result['available'] is True
    assert result['source'] == 'opencli-auto'
    assert 'HTTP 412' in result['note']


def test_no_opencli_returns_unavailable(monkeypatch):
    monkeypatch.setenv('BILI_OPENCLI_SUBTITLE', '1')
    monkeypatch.setattr(extract, '_get_opencli_cmd', lambda: '')
    monkeypatch.setattr(
        extract, '_bili_get',
        lambda *a, **k: {'code': 0, 'data': {'subtitle': {'subtitles': []}}},
    )
    result = extract.fetch_bili_subtitle('BV1xx', 123)
    assert result['available'] is False
    assert '未上传字幕' in result['note']
