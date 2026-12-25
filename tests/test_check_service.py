"""check_service must return an exit code on every failure path."""

import urllib.error
from unittest.mock import patch

import pytest

from scripts import fetch_url


def _boom(exc: BaseException):
    def _raise(*_a: object, **_k: object) -> None:
        raise exc

    return _raise


@pytest.mark.parametrize(
    "exc",
    [TimeoutError(), urllib.error.URLError(TimeoutError())],
)
def test_check_service_timeout_returns_exit_3(exc, capsys) -> None:
    with patch.object(fetch_url.urllib.request, "urlopen", _boom(exc)):
        assert fetch_url.check_service() == 3
    assert capsys.readouterr().err
