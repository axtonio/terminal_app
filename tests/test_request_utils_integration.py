"""Request and browser adapters are exercised without network connections."""

from unittest.mock import Mock

import pytest
import requests

import terminal_app.request_utils.proxy_utils as proxy_module
from terminal_app.request_utils.curlify import Curlify, RequestLike


class _Headers:
    """Werkzeug-like header pairs without a Mapping interface."""

    def items(self) -> tuple[tuple[str, str], ...]:
        return (("X-Tag", "first"), ("X-Tag", "second"))


class _FlaskCompatibleRequest:
    method = "POST"
    url = "https://example.test/path"
    headers = _Headers()
    data = b"hello"


def test_curlify_keeps_request_body_and_header_quoting():
    request = requests.Request(
        "POST",
        "https://example.test:9000/path",
        data={"message": "hello"},
        headers={"Host": "example.test", "Content-Type": "application/json"},
    )
    command = Curlify(request, localhost=True, compressed=True, verify=False).to_curl()
    assert command == (
        'curl -X POST -H "Host: https://127.0.0.1:9000/path"'
        ' -H "Content-Type: application/json"'
        ' -d \'{"message": "hello"}\' https://127.0.0.1:9000/path --compressed --insecure'
    )


@pytest.mark.parametrize("body", [None, "hello", b"hello", bytearray(b"hello")])
def test_prepared_request_body_is_text_or_absent(body):
    request = requests.Request("POST", "https://example.test/path").prepare()
    request.body = body
    assert Curlify(request).body() == (None if body is None else "hello")


def test_flask_compatible_request_does_not_require_flask() -> None:
    request: RequestLike = _FlaskCompatibleRequest()
    assert Curlify(request).to_curl() == (
        'curl -X POST -H "X-Tag: first" -H "X-Tag: second"'
        " -d 'hello' https://example.test/path"
    )


@pytest.mark.parametrize("fullscreen", [False, True])
def test_browser_factory_receives_existing_proxy_and_options(monkeypatch, fullscreen):
    driver_factory = Mock()
    monkeypatch.setattr(proxy_module, "Chrome", driver_factory)

    fetch = Mock()
    socket = Mock()
    driver_factory.return_value.start_devtools.return_value = (Mock(fetch=fetch), socket)
    result = proxy_module.open_driver(
        "user:secret@proxy.test:8000", fullscreen, 800, 600, "/custom/chromedriver"
    )

    assert result is driver_factory.return_value
    kwargs = driver_factory.call_args.kwargs
    assert kwargs["service"].path == "/custom/chromedriver"
    assert kwargs["options"].arguments == [
        "--proxy-server=http://proxy.test:8000",
        "--proxy-bypass-list=localhost;127.0.0.1",
        "--start-maximized" if fullscreen else "--window-size=800,600"
    ]
    assert kwargs["options"].experimental_options == {
        "excludeSwitches": ["enable-automation"],
        "useAutomationExtension": False,
        "detach": True,
    }
    assert "secret" not in repr(kwargs["options"].to_capabilities())
    authenticate = socket.add_callback.call_args_list[0].args[1]
    challenge = Mock(source="Proxy", origin="http://proxy.test:8000")
    event = Mock(auth_challenge=challenge)
    authenticate(event)
    fetch.AuthChallengeResponse.assert_called_with("ProvideCredentials","user","secret")
    for source, origin in [("Server","http://proxy.test:8000"),("Proxy","http://other.test:8000")]:
        challenge.source, challenge.origin = source, origin
        authenticate(event)
        fetch.AuthChallengeResponse.assert_called_with("Default")


def test_plain_proxy_does_not_start_authentication(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(proxy_module, "Chrome", factory)
    proxy_module.open_driver("proxy.test:8000")
    factory.return_value.start_devtools.assert_not_called()
    with pytest.raises(ValueError, match="credentials"):
        proxy_module.open_driver("user@proxy.test:8000")
