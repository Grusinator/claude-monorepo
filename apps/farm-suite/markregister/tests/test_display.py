from datetime import UTC, datetime

import pytest

from markregister.display import device_name, local_time

EDGE_WIN = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
CHROME_ANDROID = (
    "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)


@pytest.mark.parametrize(
    "ua, name",
    [
        (EDGE_WIN, "Edge på Windows"),
        (SAFARI_IPHONE, "Safari på iPhone"),
        (CHROME_ANDROID, "Chrome på Android"),
        (None, "Ukendt browser"),
    ],
)
def test_device_name(ua, name):
    assert device_name(ua) == name


def test_local_time_is_danish_winter_and_summer_time():
    assert local_time(datetime(2026, 12, 2, 15, 49, tzinfo=UTC)) == "02-12-2026 16:49"
    assert local_time(datetime(2027, 7, 1, 10, 0, tzinfo=UTC)) == "01-07-2027 12:00"


@pytest.mark.parametrize(
    "value, decimals, text",
    [
        (220, 2, "220"),
        (1980.0, 1, "1.980"),
        (0.5, 2, "0,5"),
        (2.25, 2, "2,25"),
        (None, 2, "–"),
        (1230, 0, "1.230"),
        (100.4, 0, "100"),
    ],
)
def test_danish_numbers(value, decimals, text):
    from markregister.display import number

    assert number(value, decimals) == text
