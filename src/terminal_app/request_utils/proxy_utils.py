from urllib.parse import unquote, urlsplit

from selenium.webdriver import Chrome
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service


def _proxy_auth(driver, address):
    devtools, connection = driver.start_devtools()
    fetch = devtools.fetch

    def authenticate(event):
        challenge = event.auth_challenge
        origin = urlsplit(challenge.origin)
        answer = fetch.AuthChallengeResponse("Default")
        if (
            challenge.source == "Proxy"
            and origin.scheme == "http"
            and origin.hostname == address.hostname
            and (origin.port or 80) == (address.port or 80)
        ):
            answer = fetch.AuthChallengeResponse(
                "ProvideCredentials",
                unquote(address.username),
                unquote(address.password),
            )
        connection.execute(fetch.continue_with_auth(event.request_id, answer))

    connection.add_callback(fetch.AuthRequired, authenticate)
    connection.add_callback(
        fetch.RequestPaused,
        lambda event: connection.execute(fetch.continue_request(event.request_id)),
    )
    connection.execute(fetch.enable(handle_auth_requests=True))


def open_driver(
    proxy: str,
    fullscreen: bool = True,
    width: int = 1920,
    height: int = 1080,
    chromedriver_path: str = "/usr/bin/chromedriver",
) -> Chrome:

    address = _address(proxy)
    host = address.hostname
    if ":" in host:
        host = f"[{host}]"
    chrome_options = Options()
    chrome_options.add_argument(f"--proxy-server=http://{host}:{address.port or 80}")
    chrome_options.add_argument("--proxy-bypass-list=localhost;127.0.0.1")

    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    chrome_options.add_experimental_option("useAutomationExtension", False)
    chrome_options.add_experimental_option("detach", True)

    if fullscreen:
        chrome_options.add_argument("--start-maximized")  # Для полноэкранного режима
    else:
        chrome_options.add_argument(
            f"--window-size={width},{height}"
        )  # Для заданного размера

    service = Service(chromedriver_path)

    driver = Chrome(service=service, options=chrome_options)
    if address.username is not None:
        try:
            _proxy_auth(driver, address)
        except Exception:
            driver.quit()
            raise
    return driver


def _address(proxy):
    address = urlsplit(f"http://{proxy}")
    if not address.hostname or address.path or address.query or address.fragment:
        raise ValueError("Expected proxy host and port")
    if (address.username is None) != (address.password is None):
        raise ValueError("Incomplete proxy credentials")
    return address
