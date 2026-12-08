"""YouTube links, caption language choice and caption text (no network)."""
import pytest

from agentx.core.errors import AppError
from agentx.services.youtube import lines_from_json3, pick_track, video_id


def test_video_id_from_links():
    for link in ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=5",
                 "https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://m.youtube.com/watch?feature=x&v=dQw4w9WgXcQ",
                 "https://www.youtube.com/embed/dQw4w9WgXcQ", "dQw4w9WgXcQ"):
        assert video_id(link) == "dQw4w9WgXcQ"
    with pytest.raises(AppError):
        video_id("https://example.com/video")


def test_pick_track_prefers_written_vietnamese():
    tracks = [{"languageCode": "en"}, {"languageCode": "vi", "kind": "asr"}, {"languageCode": "vi"}]
    assert pick_track(tracks) == {"languageCode": "vi"}
    assert pick_track(tracks, "en") == {"languageCode": "en"}
    assert pick_track([{"languageCode": "vi", "kind": "asr"}, {"languageCode": "en"}]) == {"languageCode": "vi", "kind": "asr"}
    assert pick_track([{"languageCode": "ja"}]) == {"languageCode": "ja"}
    assert pick_track([]) is None


def test_lines_from_json3_groups_by_time():
    data = {"events": [{"tStartMs": 0, "segs": [{"utf8": "Xin chào"}]},
                       {"tStartMs": 5000, "segs": [{"utf8": "các bạn"}]},
                       {"tStartMs": 40000, "segs": [{"utf8": "Phần hai"}]},
                       {"tStartMs": 41000}]}
    assert lines_from_json3(data) == "[0:00] Xin chào các bạn\n[0:40] Phần hai"
