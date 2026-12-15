"""小红书 SPA 状态抽取（xhs_state）单元测试 —— 全部为纯函数，无网络依赖。"""

import json

from url_extract import xhs_state

NOTE = {
    'noteId': '6ad465f900000000290097e7',
    'type': 'video',
    'title': '公众号排版笔记【第42期】',
    'desc': '#公众号[话题]#',
    'user': {'nickName': '皮皮QAQ', 'userId': '5ee9fa600000000001004f2a', 'avatar': 'http://a/1.jpg'},
    'illegalInfo': {'desc': '作者声明：含ai生成内容'},
    'time': 1792321254000,
    'lastUpdateTime': 1792765657000,
    'imageList': [{'width': 1263, 'height': 1684, 'url': 'http://pic/1.jpg'}],
    'interactInfo': {
        'likedCount': '5,346',
        'collectedCount': '7,885',
        'commentCount': '119',
        'shareCount': '1,027',
    },
    'video': {
        'media': {
            'video': {'duration': 122},
            'stream': {
                'h264': [{
                    'master_url': 'http://cdn/h264.mp4',
                    'backup_urls': ['http://bak/h264.mp4'],
                    'width': 720,
                    'height': 960,
                    'duration': 121800,
                }],
            },
        },
        'mediaV2': {
            'video': {
                'duration': 122,
                'width': 1080,
                'height': 1440,
                'subtitles': {
                    'zh-CN': [{'url': 'http://s/zh.srt', 'language': 'zh-CN', 'type': 0}],
                    'source': [{'url': 'http://s/source.srt', 'language': 'zh-CN', 'type': 0}],
                },
            },
            'stream': {
                'h265': [{
                    'master_url': 'http://cdn/h265.mp4',
                    'width': 720,
                    'height': 960,
                    'duration': 121800,
                }],
            },
        },
    },
}


def _html(payload):
    return (
        '<!doctype html><html><head><script>'
        '__INITIAL_STATE__=' + json.dumps(payload, ensure_ascii=False) +
        '</script></head><body></body></html>'
    )


def test_parse_initial_state_returns_note():
    html = _html({'noteData': {'data': {'noteData': NOTE}}, 'global': {}})
    note = xhs_state.parse_initial_state(html)
    assert note['title'] == '公众号排版笔记【第42期】'
    assert note['noteId'] == '6ad465f900000000290097e7'


def test_parse_initial_state_handles_missing_and_broken():
    assert xhs_state.parse_initial_state('') == {}
    assert xhs_state.parse_initial_state('<html>nothing</html>') == {}
    assert xhs_state.parse_initial_state('__INITIAL_STATE__={broken') == {}


def test_parse_initial_state_tolerates_undefined():
    html = '__INITIAL_STATE__={"noteData":{"data":{"noteData":{"title":"x","extra":undefined}}}}</script>'
    note = xhs_state.parse_initial_state(html)
    assert note.get('title') == 'x'


def test_note_identity_and_interactions():
    ident = xhs_state.note_identity(NOTE)
    assert ident['author'] == '皮皮QAQ'
    assert ident['illegal_info'] == '作者声明：含ai生成内容'
    assert ident['publish_ts_ms'] == 1792321254000
    inter = xhs_state.note_interactions(NOTE)
    assert inter['liked_count'] == '5,346'
    assert inter['share_count'] == '1,027'


def test_video_streams_reads_both_media_and_mediav2():
    streams = xhs_state.video_streams(NOTE)
    assert streams['h264_url'] == 'http://cdn/h264.mp4'
    assert streams['h265_url'] == 'http://cdn/h265.mp4'
    assert streams['duration_sec'] == 122


def test_subtitle_tracks_prefers_zh_cn():
    tracks = xhs_state.subtitle_tracks(NOTE)
    assert tracks[0]['group'] == 'zh-CN'
    assert tracks[0]['url'] == 'http://s/zh.srt'
    assert any(t['group'] == 'source' for t in tracks)


def test_parse_srt():
    srt = (
        '1\n00:00:00,000 --> 00:00:06,900\n'
        '想让公众号有苹果那种高级感\n\n'
        '2\n00:00:06,910 --> 00:00:13,650\n'
        '先说留白\n'
    )
    full, segs = xhs_state.parse_srt(srt)
    assert len(segs) == 2
    assert segs[0]['timestamp'] == 0.0
    assert segs[1]['timestamp'] == 6.91
    assert '先说留白' in full


def test_parse_srt_empty():
    assert xhs_state.parse_srt('') == ('', [])
