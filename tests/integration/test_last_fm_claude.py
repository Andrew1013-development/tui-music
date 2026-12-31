import asyncio
import importlib
import itertools
import logging
import os
import sqlite3
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pylast
import pytest
from textual.app import App

from app.core.config import Configuration
from app.core.controller import LibraryController
from app.core.database import Database
from app.core.online import last_fm
from app.core.online.last_fm import LastFM, LastFMError, LinkExpired, NotApproved, State
from app.core.scrobble import Scrobble

SERVICE = "TUIMusic last.fm"


class FakeKeyGenerator:
    """Stands in for pylast's SessionKeyGenerator. As there, only the generator that made a link knows its token."""
    answer = ("ann's key", "ann")  # what last.fm says to an approved link, or the exception pylast raises
    numbers = itertools.count()
    def __init__(self, network):
        self.network = network
        self.links = []
    def get_web_auth_url(self):
        if isinstance(self.answer, Exception):
            raise self.answer
        self.links.append(f"https://www.last.fm/api/auth/?token={next(self.numbers)}")
        return self.links[-1]
    def get_web_auth_session_key_username(self, url):
        if url not in self.links:
            raise pylast.WSError(self.network, "4", "Invalid authentication token supplied")
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def last_fm_says(monkeypatch):
    """Set last.fm's answer to a sign-in: (session key, user name), or an exception."""
    monkeypatch.setattr(last_fm, "SessionKeyGenerator", FakeKeyGenerator)
    def _say(answer):
        monkeypatch.setattr(FakeKeyGenerator, "answer", answer)
    return _say


@pytest.fixture
def make_last_fm(tmp_path, fake_keychain, last_fm_says):
    """A LastFM on the config, database, .env and keychain of this test. Calling it again is a relaunch."""
    def _make(user="", key=None, api_key=True):
        if api_key:
            write_env(tmp_path, "LASTFM_API_KEY=abc\nLASTFM_API_SECRET=def\n")
        cf = Configuration(str(tmp_path / "config.toml"))
        if user:
            cf.last_fm_user = user
        if key:
            fake_keychain.passwords[SERVICE, user] = key
        app = SimpleNamespace(cf=cf, db=Database(str(tmp_path / "database.db")), posted=[], call_from_thread=lambda f, *args: f(*args))
        app.post_message = app.posted.append
        app.library = LibraryController(app)
        networks = []  # test-only handle: the API key and secret of each network it made
        lf = LastFM(app, network_factory=lambda *args: networks.append(args) or args)
        lf.networks = networks
        return lf
    return _make


def write_env(folder, text, encoding="utf-8"):
    (folder / ".env").write_text(text, encoding=encoding)


def sign_in(lf):
    return lf.finish_sign_in(lf.begin_sign_in())


def wait_until(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def in_thread(target, *args):
    """Run a blocking call as the app does, off the UI thread. result() waits for it, and raises what it raised."""
    outcome = {}
    def run():
        try:
            outcome["value"] = target(*args)
        except Exception as e:
            outcome["error"] = e
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    def result():
        thread.join(3)
        assert not thread.is_alive(), "still running"
        if "error" in outcome:
            raise outcome["error"]
        return outcome["value"]
    return result


class Gate:
    """Holds up the first call to a method, so a test can act while it is in progress."""
    def __init__(self, monkeypatch, owner, name):
        self.reached, self.open = threading.Event(), threading.Event()
        real = getattr(owner, name)
        def wait(*args):
            first = not self.reached.is_set()
            self.reached.set()
            assert not first or self.open.wait(3), "the gate was never opened"
            return real(*args)
        monkeypatch.setattr(owner, name, wait)


def test_a_test_that_would_reach_last_fm_fails(make_last_fm):
    lf = LastFM(make_last_fm().app)
    with pytest.raises(AssertionError, match="tried to reach last.fm"):
        lf.begin_sign_in()


class TestState:
    @pytest.mark.parametrize("user, key, api_key, state", [
        ("", None, False, State.NO_API_KEY), ("ann", "k", False, State.NO_API_KEY),
        ("", None, True, State.SIGNED_OUT), ("ann", "k", True, State.SIGNED_IN), ("ann", None, True, State.EXPIRED),
    ])
    def test_state_after_load(self, make_last_fm, user, key, api_key, state):
        lf = make_last_fm(user, key, api_key)
        lf.load_session()
        assert (lf.state, lf.username) == (state, user)
    def test_a_saved_user_counts_as_signed_in_until_the_keychain_is_read(self, make_last_fm):
        lf = make_last_fm("ann")
        assert lf.state is State.SIGNED_IN
        lf.load_session()
        assert lf.state is State.EXPIRED
    def test_a_missing_api_key_leaves_the_saved_setting_alone(self, make_last_fm, fake_keychain):
        lf = make_last_fm("ann", "k", api_key=False)
        lf.app.cf.last_fm = True
        lf.load_session()
        assert lf.state is State.NO_API_KEY
        assert (lf.app.cf.last_fm, lf.app.cf.last_fm_user) == (True, "ann")
        relaunched = make_last_fm()  # .env is fixed now
        relaunched.load_session()
        assert (relaunched.state, relaunched.app.cf.last_fm) == (State.SIGNED_IN, True)
    def test_a_keychain_that_cannot_be_read_counts_as_no_key(self, make_last_fm, fake_keychain):
        lf = make_last_fm("ann", "k")
        fake_keychain.broken = True
        lf.load_session()
        assert lf.state is State.EXPIRED
    def test_the_keychain_is_left_alone_while_nobody_is_signed_in(self, make_last_fm):
        keychain = Mock()
        lf = LastFM(make_last_fm().app, keychain=keychain)
        lf.load_session()
        lf.sign_out()  # as Reset does
        assert lf.state is State.SIGNED_OUT
        assert keychain.mock_calls == []


class TestApiKey:
    """begin_sign_in makes a network from the API key and secret, which shows what was read."""
    def read_as(self, lf):
        lf.begin_sign_in()
        return lf.networks[-1]
    @pytest.mark.parametrize("text", [
        "",
        "LASTFM_API_KEY=  \nLASTFM_API_SECRET=def\n",
        "LASTFM_API_KEY=abc\nLASTFM_API_SECRET='  '\n",
        "LASTFM_API_KEY\nLASTFM_API_SECRET=def\n",
        "LASTFM_API_KEY=abc\n",
    ])
    def test_a_blank_or_missing_value_means_no_api_key(self, make_last_fm, tmp_path, text):
        write_env(tmp_path, text)
        assert make_last_fm(api_key=False).state is State.NO_API_KEY
    def test_values_are_stripped(self, make_last_fm, tmp_path):
        write_env(tmp_path, "LASTFM_API_KEY='  abc '\nLASTFM_API_SECRET =  def  \n")
        assert self.read_as(make_last_fm(api_key=False)) == ("abc", "def")
    def test_a_file_saved_by_notepad_is_read(self, make_last_fm, tmp_path):
        write_env(tmp_path, "LASTFM_API_KEY=abc\nLASTFM_API_SECRET=def\n", encoding="utf-8-sig")
        assert self.read_as(make_last_fm(api_key=False)) == ("abc", "def")
    def test_an_unreadable_file_does_not_stop_the_app(self, make_last_fm, tmp_path, caplog):
        write_env(tmp_path, "LASTFM_API_KEY=abc\nLASTFM_API_SECRET=def\n", encoding="utf-16")  # PowerShell's > writes this
        assert make_last_fm(api_key=False).state is State.NO_API_KEY
        assert ".env could not be read" in caplog.text
    def test_the_environment_wins_over_the_env_file(self, make_last_fm, monkeypatch):
        monkeypatch.setenv("LASTFM_API_KEY", " env key ")
        monkeypatch.setenv("LASTFM_API_SECRET", " ")  # blank, so .env's counts
        assert self.read_as(make_last_fm()) == ("env key", "def")
    def test_nothing_else_in_env_reaches_the_process(self, make_last_fm, tmp_path):
        write_env(tmp_path, "LASTFM_API_KEY=abc\nLASTFM_API_SECRET=def\nLASTFM_PASSWORD=hunter2\n")
        before = dict(os.environ)
        assert make_last_fm(api_key=False).state is State.SIGNED_OUT
        assert dict(os.environ) == before


class TestSignIn:
    def test_signing_in_saves_the_account_and_turns_the_switch_on(self, make_last_fm, fake_keychain, tmp_path):
        lf = make_last_fm()
        lf.load_session()
        assert sign_in(lf) is True
        assert (lf.state, lf.username) == (State.SIGNED_IN, "ann")
        assert fake_keychain.passwords == {(SERVICE, "ann"): "ann's key"}
        saved = Configuration(str(tmp_path / "config.toml"))
        assert (saved.last_fm_user, saved.last_fm) == ("ann", True)
        assert "ann's key" not in (tmp_path / "config.toml").read_text(encoding="utf-8")
        relaunched = make_last_fm()
        relaunched.load_session()
        assert relaunched.state is State.SIGNED_IN
    def test_a_broken_keychain_still_signs_in_until_quit(self, make_last_fm, fake_keychain):
        lf = make_last_fm()
        fake_keychain.broken = True
        assert sign_in(lf) is False
        lf.load_session()
        assert (lf.state, lf.app.cf.last_fm) == (State.SIGNED_IN, True)
        relaunched = make_last_fm()
        relaunched.load_session()
        assert relaunched.state is State.EXPIRED
    def test_a_keychain_that_keeps_nothing_counts_as_broken(self, make_last_fm, monkeypatch, fake_keychain):
        monkeypatch.setattr(fake_keychain, "set_password", lambda *args: None)  # keyring's null backend: no error, nothing kept
        lf = make_last_fm()
        assert sign_in(lf) is False
        assert lf.state is State.SIGNED_IN
    def test_signing_in_clears_a_refused_api_key(self, make_last_fm):
        lf = make_last_fm("ann", "k")
        lf.load_session()
        lf._key_refused = True  # the sender sets it
        assert lf.state is State.KEY_REFUSED
        sign_in(lf)
        assert lf.state is State.SIGNED_IN
    def test_a_different_user_drops_the_first_users_key_and_plays(self, make_last_fm, fake_keychain, last_fm_says):
        lf = make_last_fm("ann", "k")
        lf.app.library.save_scrobble("ann", Scrobble("A", "T", 1))
        lf.app.library.save_scrobble("bob", Scrobble("B", "U", 2))
        last_fm_says(("bob's key", "bob"))
        sign_in(lf)
        assert (lf.state, lf.username) == (State.SIGNED_IN, "bob")
        assert fake_keychain.passwords == {(SERVICE, "bob"): "bob's key"}
        assert lf.app.db.get_scrobbles("ann") == []
        assert [play.title for _, play in lf.app.db.get_scrobbles("bob")] == ["U"]
    def test_the_same_user_in_another_case_keeps_their_plays(self, make_last_fm, fake_keychain):
        lf = make_last_fm("Ann", "old key")
        lf.app.library.save_scrobble("Ann", Scrobble("A", "T", 1))
        sign_in(lf)
        assert lf.username == "ann"
        assert [play.title for _, play in lf.app.db.get_scrobbles("ann")] == ["T"]
        assert fake_keychain.passwords == {(SERVICE, "ann"): "ann's key"}  # no key left behind under the old spelling
    def test_a_locked_database_does_not_stop_a_sign_in(self, make_last_fm, monkeypatch):
        lf = make_last_fm("bob")
        monkeypatch.setattr(lf.app.db, "delete_scrobbles_except", Mock(side_effect=sqlite3.OperationalError("database is locked")))
        assert sign_in(lf) is True
        assert (lf.state, lf.username) == (State.SIGNED_IN, "ann")
    def test_an_earlier_link_still_works(self, make_last_fm):
        lf = make_last_fm()
        first = lf.begin_sign_in()
        lf.begin_sign_in()
        assert lf.finish_sign_in(first) is True
    @pytest.mark.parametrize("code, error", [(14, NotApproved), (15, LinkExpired), (11, LastFMError)])
    def test_a_failed_approval_changes_nothing(self, make_last_fm, fake_keychain, last_fm_says, code, error):
        lf = make_last_fm("bob")
        lf.app.library.save_scrobble("bob", Scrobble("B", "U", 2))
        lf.load_session()
        url = lf.begin_sign_in()
        last_fm_says(pylast.WSError(None, str(code), "last.fm's reason"))
        with pytest.raises(LastFMError) as raised:
            lf.finish_sign_in(url)
        assert type(raised.value) is error
        assert (lf.state, lf.username, lf.app.cf.last_fm) == (State.EXPIRED, "bob", False)
        assert (len(lf.app.db.get_scrobbles("bob")), fake_keychain.passwords) == (1, {})
        last_fm_says(("ann's key", "ann"))
        assert lf.finish_sign_in(url) is True  # approved now, with the same link
    @pytest.mark.parametrize("answer, message", [
        (pylast.WSError(None, "10", "Invalid API key"), "Invalid API key"),
        (pylast.WSError(None, "14", "Unauthorized Token"), "approve"),
        (pylast.WSError(None, "15", "Token expired"), "expired"),
        (pylast.WSError(None, "11", ""), "error 11"),
        (pylast.WSError(None, "", "no code"), "no code"),
        (pylast.WSError(None, 503, "Connection to the API failed with HTTP code 503"), "error 503"),
        (pylast.NetworkError(None, OSError("secret text")), "reach last.fm"),
        (pylast.MalformedResponseError(None, ValueError("secret text")), "answer"),
        (IndexError("secret text"), "answer"),  # pylast's, for an answer without the element it reads
    ])
    @pytest.mark.parametrize("step", ["begin", "finish"])
    def test_every_failure_has_a_message_for_the_user(self, make_last_fm, last_fm_says, caplog, answer, message, step):
        lf = make_last_fm()
        url = lf.begin_sign_in()
        last_fm_says(answer)
        with pytest.raises(LastFMError, match=f"(?i){message}") as raised:
            lf.finish_sign_in(url) if step == "finish" else lf.begin_sign_in()
        assert "secret text" not in f"{raised.value}{caplog.text}"
        assert raised.value.__cause__ is None and raised.value.__suppress_context__  # so a traceback doesn't show pylast's exception


class TestSignOut:
    def test_signing_out_forgets_the_account_key_and_plays(self, make_last_fm, fake_keychain, tmp_path):
        lf = make_last_fm("ann", "k")
        lf.app.cf.last_fm = True
        lf.app.library.save_scrobble("ann", Scrobble("A", "T", 1))
        lf.load_session()
        lf.sign_out()
        assert (lf.state, lf.username) == (State.SIGNED_OUT, "")
        saved = Configuration(str(tmp_path / "config.toml"))
        assert (saved.last_fm_user, saved.last_fm) == ("", False)
        wait_until(lambda: not fake_keychain.passwords and not lf.app.db.get_scrobbles("ann"))
    def test_signing_out_never_waits_for_the_keychain(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("ann", "k")
        lf.load_session()
        keychain = Gate(monkeypatch, fake_keychain, "delete_password")
        lf.sign_out()
        assert keychain.reached.wait(3)
        assert lf.state is State.SIGNED_OUT
        assert fake_keychain.passwords  # still deleting
        keychain.open.set()
        wait_until(lambda: not fake_keychain.passwords)
    def test_a_broken_keychain_or_a_locked_database_does_not_stop_the_rest(self, make_last_fm, fake_keychain, monkeypatch, caplog):
        lf = make_last_fm("ann", "k")
        locked = Mock(side_effect=sqlite3.OperationalError("database is locked"))
        monkeypatch.setattr(lf.app.db, "delete_scrobbles_except", locked)
        fake_keychain.broken = True
        lf.sign_out()
        wait_until(lambda: "database is locked" in caplog.text)
        assert lf.state is State.SIGNED_OUT
        locked.assert_called_once_with("")
    def test_signing_in_again_during_the_cleanup_keeps_the_new_key(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("ann", "old key")
        lf.load_session()
        lf.app.library.save_scrobble("ann", Scrobble("A", "T", 1))
        keychain = Gate(monkeypatch, fake_keychain, "delete_password")
        lf.sign_out()
        assert keychain.reached.wait(3)
        result = in_thread(sign_in, lf)
        time.sleep(0.05)  # long enough to overtake a cleanup that didn't hold it up
        keychain.open.set()
        assert result() is True
        assert (lf.state, fake_keychain.passwords) == (State.SIGNED_IN, {(SERVICE, "ann"): "ann's key"})
        assert lf.app.db.get_scrobbles("ann") == []
    def test_a_late_cleanup_leaves_the_new_sign_in_alone(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("ann", "old key")
        threads = []
        monkeypatch.setattr(last_fm, "Thread", lambda target, args, daemon: threads.append((target, args)) or Mock())
        lf.sign_out()
        sign_in(lf)
        lf.app.library.save_scrobble("ann", Scrobble("A", "T", 1))
        [(cleanup, args)] = threads
        cleanup(*args)
        assert fake_keychain.passwords == {(SERVICE, "ann"): "ann's key"}
        assert len(lf.app.db.get_scrobbles("ann")) == 1
    def test_signing_out_while_last_fm_answers_a_sign_in_is_final(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("bob", "bob's key")
        url = lf.begin_sign_in()
        answer = Gate(monkeypatch, FakeKeyGenerator, "get_web_auth_session_key_username")
        result = in_thread(lf.finish_sign_in, url)
        assert answer.reached.wait(3)
        lf.sign_out()  # Reset, while "I've approved it" is still working
        answer.open.set()
        with pytest.raises(LinkExpired):
            result()
        assert (lf.state, lf.username, lf.app.cf.last_fm) == (State.SIGNED_OUT, "", False)
        wait_until(lambda: not fake_keychain.passwords)
        with pytest.raises(LinkExpired):
            lf.finish_sign_in(url)
    def test_signing_in_while_the_keychain_is_read_is_final(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("bob")
        keychain = Gate(monkeypatch, fake_keychain, "get_password")
        result = in_thread(lf.load_session)
        assert keychain.reached.wait(3)
        assert sign_in(lf) is True  # doesn't wait for the read, which may be asking the user to unlock the keychain
        keychain.open.set()
        result()
        assert (lf.state, lf.username) == (State.SIGNED_IN, "ann")
    def test_signing_out_while_the_keychain_is_read_is_final(self, make_last_fm, fake_keychain, monkeypatch):
        lf = make_last_fm("ann", "k")
        keychain = Gate(monkeypatch, fake_keychain, "get_password")
        result = in_thread(lf.load_session)
        assert keychain.reached.wait(3)
        lf.sign_out()
        keychain.open.set()
        result()
        wait_until(lambda: not fake_keychain.passwords)
        assert (lf.state, lf._session) == (State.SIGNED_OUT, None)


async def test_signing_in_and_out_of_a_running_app_never_deadlocks(make_last_fm, fake_keychain, monkeypatch):
    """The other tests call back directly. In the app a sign-in waits for the UI thread, so that thread must never wait for the sign-in."""
    services = make_last_fm().app
    app = App()
    app.cf, app.db, app.library = services.cf, services.db, services.library
    lf = LastFM(app, network_factory=Mock())
    async with app.run_test():
        saving = Gate(monkeypatch, fake_keychain, "set_password")
        signing_in = asyncio.create_task(asyncio.to_thread(sign_in, lf))
        while not saving.reached.is_set():
            await asyncio.sleep(0.01)
        assert lf.state is State.SIGNED_IN
        app.library.save_scrobble("ann", Scrobble("A", "T", 1))
        started = time.monotonic()
        lf.sign_out()  # during the sign-in, which still has the key to save
        assert time.monotonic() - started < 1.0
        saving.open.set()
        await asyncio.wait_for(signing_in, 3)
        assert lf.state is State.SIGNED_OUT
        wait_until(lambda: not fake_keychain.passwords and not app.db.get_scrobbles("ann"))


XML = '<?xml version="1.0" encoding="UTF-8"?><lfm status="ok">{}</lfm>'


def test_no_session_key_in_the_log_at_debug(make_last_fm, monkeypatch, tmp_path, fake_keychain, caplog):
    monkeypatch.chdir(tmp_path)  # main opens tuimusic.log in the current folder
    handlers = logging.root.handlers[:]
    importlib.import_module("main")
    for handler in set(logging.root.handlers) - set(handlers):
        handler.close()
    logging.root.handlers[:] = handlers  # its basicConfig(force=True) took caplog's off
    # the real pylast and its HTTP client, which log what they send and get, with canned answers in place of the network
    monkeypatch.setattr(last_fm, "SessionKeyGenerator", pylast.SessionKeyGenerator)
    client = pylast.httpx.Client
    def answer(request):
        if b"auth.getToken" in request.content:
            return pylast.httpx.Response(200, text=XML.format("<token>the token</token>"))
        return pylast.httpx.Response(200, text=XML.format("<session><name>ann</name><key>ann's key</key></session>"))
    monkeypatch.setattr(pylast.httpx, "Client", lambda **kwargs: client(base_url=kwargs["base_url"], transport=pylast.httpx.MockTransport(answer)))
    caplog.set_level(logging.DEBUG)
    lf = LastFM(make_last_fm().app, network_factory=pylast.LastFMNetwork)
    assert sign_in(lf) is True
    fake_keychain.broken = True
    assert sign_in(lf) is False  # the keychain's own errors can hold the key too
    lf.sign_out()
    wait_until(lambda: "delete the last.fm session key" in caplog.text)
    assert "ann's key" not in caplog.text and "the token" not in caplog.text
    assert not {record.name.split(".")[0] for record in caplog.records} & {"pylast", "httpx2", "httpcore2"}
