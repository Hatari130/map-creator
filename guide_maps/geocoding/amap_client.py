"""AMap place-search client."""

from __future__ import annotations

import os
import time
from typing import Any

import requests

from guide_maps.core.config import load_amap_config
from guide_maps.core.utils import as_text, clean_placeholder_key

from .coordinate_transform import parse_lnglat
from .schemas import AMapPOICandidate


class AMapClientError(RuntimeError):
    pass


class AMapClient:
    endpoint = "https://restapi.amap.com/v3/place/text"

    def __init__(
        self,
        api_key: str | None = None,
        timeout: int = 12,
        min_request_interval: float | None = None,
        qps_retries: int | None = None,
        qps_retry_delay: float | None = None,
    ):
        config = load_amap_config()
        self.api_key = api_key or os.environ.get("AMAP_KEY") or clean_placeholder_key(config.get("api_key"))
        self.timeout = int(timeout or config.get("timeout") or 12)
        self.min_request_interval = max(0.0, float(config.get("min_request_interval", 0.8) if min_request_interval is None else min_request_interval))
        self.qps_retries = max(0, int(config.get("qps_retries", 3) if qps_retries is None else qps_retries))
        self.qps_retry_delay = max(0.0, float(config.get("qps_retry_delay", 1.5) if qps_retry_delay is None else qps_retry_delay))
        self._last_request_started: float | None = None
        if not self.api_key:
            raise AMapClientError("AMap API key is not set. Fill config.local.json or set AMAP_KEY.")

    def search_text(self, keyword: str, city: str, offset: int = 20) -> list[AMapPOICandidate]:
        params = {
            "key": self.api_key,
            "keywords": keyword,
            "city": city,
            "citylimit": "true",
            "offset": offset,
            "page": 1,
            "extensions": "base",
            "output": "json",
        }
        payload = self._request_with_qps_retry(params, keyword)

        candidates: list[AMapPOICandidate] = []
        for item in payload.get("pois", []):
            location = item.get("location")
            if not location:
                continue
            try:
                lng, lat = parse_lnglat(location)
            except (TypeError, ValueError):
                continue
            candidates.append(
                AMapPOICandidate(
                    poi_id=str(item.get("id") or ""),
                    name=str(item.get("name") or ""),
                    address=as_text(item.get("address")),
                    province=as_text(item.get("pname")),
                    city=as_text(item.get("cityname")),
                    district=as_text(item.get("adname")),
                    type=as_text(item.get("type")),
                    typecode=as_text(item.get("typecode")),
                    lng_gcj02=lng,
                    lat_gcj02=lat,
                    raw=item,
                )
            )
        return candidates

    def _request_with_qps_retry(self, params: dict[str, Any], keyword: str) -> dict[str, Any]:
        for attempt in range(self.qps_retries + 1):
            self._wait_for_request_slot()
            response = requests.get(self.endpoint, params=params, timeout=self.timeout)
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            info = str(payload.get("info") or "unknown AMap error")
            if payload.get("status") == "1":
                return payload
            if info != "CUQPS_HAS_EXCEEDED_THE_LIMIT" or attempt >= self.qps_retries:
                raise AMapClientError(f"AMap search failed for {keyword!r}: {info}")
            delay = self.qps_retry_delay * (2**attempt)
            print(f"[!] AMap QPS limit reached for {keyword!r}; retrying in {delay:g}s ({attempt + 1}/{self.qps_retries})...")
            time.sleep(delay)
        raise AssertionError("unreachable")

    def _wait_for_request_slot(self) -> None:
        if self._last_request_started is not None:
            remaining = self.min_request_interval - (time.monotonic() - self._last_request_started)
            if remaining > 0:
                time.sleep(remaining)
        self._last_request_started = time.monotonic()

