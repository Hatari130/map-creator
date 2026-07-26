from __future__ import annotations

from guide_maps.geocoding.amap_client import AMapClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_search_text_retries_after_amap_qps_limit(monkeypatch):
    responses = iter(
        [
            FakeResponse({"status": "0", "info": "CUQPS_HAS_EXCEEDED_THE_LIMIT"}),
            FakeResponse(
                {
                    "status": "1",
                    "pois": [
                        {
                            "id": "poi-1",
                            "name": "小满cafe",
                            "location": "114.412,23.089",
                        }
                    ],
                }
            ),
        ]
    )
    waits = []
    monkeypatch.setattr("guide_maps.geocoding.amap_client.requests.get", lambda *args, **kwargs: next(responses))
    monkeypatch.setattr("guide_maps.geocoding.amap_client.time.sleep", waits.append)

    client = AMapClient(api_key="test", min_request_interval=0, qps_retries=2, qps_retry_delay=1.5)
    candidates = client.search_text("小满cafe", city="惠州")

    assert [candidate.name for candidate in candidates] == ["小满cafe"]
    assert waits == [1.5]


def test_search_text_keeps_non_qps_amap_errors(monkeypatch):
    monkeypatch.setattr(
        "guide_maps.geocoding.amap_client.requests.get",
        lambda *args, **kwargs: FakeResponse({"status": "0", "info": "INVALID_USER_KEY"}),
    )
    client = AMapClient(api_key="test", min_request_interval=0)

    try:
        client.search_text("小满cafe", city="惠州")
    except Exception as exc:
        assert "INVALID_USER_KEY" in str(exc)
    else:
        raise AssertionError("Expected AMapClientError")
