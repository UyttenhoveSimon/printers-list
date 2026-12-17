"""The fetcher's reading of what a site answered; the session is a fake."""

from types import SimpleNamespace

import pytest
import requests

from printers.browser import Browser
from printers.fetch import BotWallError, Fetcher, FetchError, PageGoneError


class Response:
    def __init__(self, status=200, text="", content_type="text/plain", body=None):
        self.status_code = status
        self.text = text
        self.headers = {"Content-Type": content_type}
        self.body = body

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


class Session:
    def __init__(self, response):
        self.response = response
        self.headers = {}

    def get(self, url, **kwargs):
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def fetcher(response):
    return Fetcher(session=Session(response), delay=0)


def test_text():
    assert fetcher(Response(text="hello")).text("https://a.example/") == "hello"


@pytest.mark.parametrize("status", [401, 403, 429])
def test_refusals_are_walls(status):
    with pytest.raises(BotWallError):
        fetcher(Response(status)).text("https://a.example/")


def test_challenge_pages_are_walls():
    page = Response(text='<script src="/cdn-cgi/challenge-platform/x.js">')
    with pytest.raises(BotWallError, match="challenge-platform"):
        fetcher(page).text("https://a.example/")


def test_an_image_instead_of_a_list_is_an_error():
    with pytest.raises(FetchError, match="image/png"):
        fetcher(Response(content_type="image/png")).text("https://a.example/")


@pytest.mark.parametrize("status", [404, 410])
def test_a_missing_page_is_gone(status):
    with pytest.raises(PageGoneError):
        fetcher(Response(status)).text("https://a.example/")


def test_other_statuses_and_network_errors():
    with pytest.raises(FetchError, match="HTTP 500") as raised:
        fetcher(Response(500)).text("https://a.example/")
    assert not isinstance(raised.value, PageGoneError)
    with pytest.raises(FetchError):
        fetcher(requests.ConnectionError("reset")).text("https://a.example/")


def test_json():
    assert fetcher(Response(404, body={})).json("https://a.example/", {}) == (404, {})
    with pytest.raises(FetchError, match="not JSON"):
        fetcher(Response(502)).json("https://a.example/", {})


def test_the_user_agent_says_who_it_is():
    session = Session(Response())
    Fetcher(session=session)
    assert "printers-list" in session.headers["User-Agent"]


def test_a_page_carrying_the_imperva_script_is_not_a_wall():
    page = Response(
        text='<script src="/_Incapsula_Resource?SWJIYLWA=1"></script><h1>Printer</h1>'
    )
    assert "Printer" in fetcher(page).text("https://a.example/")
    blocked = Response(text="Request unsuccessful. Incapsula incident ID: 123")
    with pytest.raises(BotWallError):
        fetcher(blocked).text("https://a.example/")


class EvictedResponse:
    status = 200

    def text(self):
        raise RuntimeError("Request content was evicted from inspector cache")


class RenderedPage:
    def goto(self, url, timeout):
        return EvictedResponse()

    def content(self):
        return "<html>rendered</html>"


def test_the_browser_falls_back_to_the_page_when_chromium_drops_the_body():
    """Fakes for rustwright's page: a redirect's body is often gone from its cache."""
    browser = Browser(delay=0)
    browser._page = RenderedPage()  # no Chromium in unit tests
    assert browser.text("https://www.hp.com/x") == "<html>rendered</html>"


class SlowToStartChromium:
    """Synthetic: rustwright's browser, whose first tab misses its 5 s limit."""

    def __init__(self):
        self.calls = 0

    def new_page(self):
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("timed out after 5000 ms")
        return RenderedPage()


def test_the_browser_retries_a_first_tab_that_times_out(monkeypatch):
    chromium = SlowToStartChromium()
    engine = SimpleNamespace(chromium=SimpleNamespace(launch=lambda headless: chromium))
    monkeypatch.setattr(
        "rustwright.sync_api.sync_playwright",
        lambda: SimpleNamespace(start=lambda: engine),
    )
    monkeypatch.setattr("printers.browser.time.sleep", lambda seconds: None)
    browser = Browser(delay=0)
    assert browser.text("https://www.hp.com/x") == "<html>rendered</html>"
    assert chromium.calls == 2
