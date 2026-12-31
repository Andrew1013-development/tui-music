import logging
import os
import sqlite3
from contextlib import contextmanager
from enum import Enum, auto
from threading import Lock, Thread
from typing import Callable

from dotenv import dotenv_values
from pylast import LastFMNetwork, NetworkError, SessionKeyGenerator, WSError
from textual.app import App

from .. import scrobble

ENV_FILE = ".env" # in the folder TUIMusic is started from, next to config.toml
SERVICE = "TUIMusic last.fm" # the keychain entry, under the last.fm user name

keyring = None # imported on first use, off the UI thread: it would add about 0.2 s to every launch
logger = logging.getLogger(__name__)

class State(Enum):
    NO_API_KEY = auto()
    SIGNED_OUT = auto()
    SIGNED_IN = auto()
    EXPIRED = auto() # a user name with no session key
    KEY_REFUSED = auto() # last.fm refused the API key; forgotten at the next launch or sign-in

class LastFMError(Exception):
    """A sign-in request failed. Its text is for the user."""

class NotApproved(LastFMError):
    def __str__(self):
        return "TUIMusic isn't approved yet. Approve it in your browser first."

class LinkExpired(LastFMError):
    def __str__(self):
        return "That link has expired. Sign in again to get a new one."

def _system_keychain():
    global keyring
    if keyring is None:
        import keyring
    return keyring

@contextmanager
def _keychain_errors(action: str):
    """A keychain that fails never stops the app. Only the type of the error is logged: its text could hold the key."""
    try:
        yield
    except Exception as e: # each backend raises its own, and with no usable one every call does
        logger.warning(f"The keychain could not {action} the last.fm session key: {type(e).__name__}")

def _read_api_key() -> tuple[str, str]:
    """The API key and secret, from the environment or else from .env. A missing or blank one is ""."""
    try:
        env = dotenv_values(ENV_FILE)
    except (OSError, UnicodeDecodeError) as e:
        logger.warning(f".env could not be read: {type(e).__name__}")
        env = {}
    def read(name: str) -> str:
        return os.environ.get(name, "").strip() or (env.get(name) or "").strip()
    return read("LASTFM_API_KEY"), read("LASTFM_API_SECRET")

def _ask(request: Callable, *args):
    """
    Make one sign-in request.

    :raises LastFMError: it failed. The text is ours or last.fm's own, never pylast's: that can hold a secret
    """
    try:
        return request(*args)
    except WSError as e:
        code = int(e.status or 0) # last.fm's codes come as text, and an HTTP status as a number
        logger.warning(f"last.fm refused a sign-in request with error {code}")
        error = {14: NotApproved, 15: LinkExpired}.get(code, LastFMError)
        reason = str(e) if code < 500 else ""
        raise error(reason or f"last.fm answered with error {code}. Try again later.") from None
    except NetworkError as e:
        logger.warning(f"last.fm could not be reached: {type(e.underlying_error).__name__}")
        raise LastFMError("Couldn't reach last.fm. Check your connection and try again.") from None
    except Exception as e:
        logger.error(f"last.fm's answer to a sign-in request could not be read: {type(e).__name__}")
        raise LastFMError("last.fm's answer couldn't be read. Try again later.") from None

class LastFM:
    """
    The user's last.fm account. config.toml holds the user name, and only the system keychain holds the session key.

    The user name changes only on the UI thread. begin_sign_in, finish_sign_in and load_session block on last.fm or the
    keychain, so call them from another thread.
    """
    app: App

    def __init__(
        self,
        app: App,
        network_factory: Callable[..., LastFMNetwork] | None = None,
        keychain=None,
        retry_wait: Callable[[int], float] = scrobble.retry_wait,
    ):
        """
        :param network_factory: None for LastFMNetwork
        :param keychain: an object with keyring's get_password, set_password and delete_password. None for keyring
        :param retry_wait: seconds to wait after a number of failed sends
        """
        self.app = app
        self._network_factory = network_factory
        self._keychain = keychain
        self._retry_wait = retry_wait
        self._api_key, self._api_secret = _read_api_key()
        self._session: tuple[str, str] | None = None # user name and session key in one value, so no thread can mix two accounts
        self._loaded = False # whether _session is known: the keychain was read, or the user signed in or out
        self._key_refused = False
        self._links: dict[str, SessionKeyGenerator] = {} # only the generator that made a link can finish it
        self._lock = Lock() # one keychain change at a time. The UI thread never takes it: its holder may wait for the UI
    @property
    def username(self) -> str:
        return self.app.cf.last_fm_user
    @property
    def state(self) -> State:
        if not (self._api_key and self._api_secret):
            return State.NO_API_KEY
        if not self.username:
            return State.SIGNED_OUT
        if self._key_refused:
            return State.KEY_REFUSED
        if self._loaded and self._session is None:
            return State.EXPIRED
        return State.SIGNED_IN
    # signing in and out
    def begin_sign_in(self) -> str:
        """
        Get a link where the user can approve TUIMusic.

        :raises LastFMError: last.fm gave none
        """
        generator = SessionKeyGenerator((self._network_factory or LastFMNetwork)(self._api_key, self._api_secret))
        url = _ask(generator.get_web_auth_url)
        self._links[url] = generator
        return url
    def finish_sign_in(self, url: str) -> bool:
        """
        Sign in the user who approved the link. Another user's session key and unsent plays are deleted.

        :param url: what begin_sign_in returned
        :return: False if the keychain couldn't keep the session key, so it is lost when the app quits
        :raises NotApproved: the user has not approved it yet. The link still works
        :raises LinkExpired: the link is too old, or the user signed out since
        :raises LastFMError: the request failed
        """
        generator = self._links.get(url)
        if generator is None:
            raise LinkExpired
        key, username = _ask(generator.get_web_auth_session_key_username, url)
        with self._lock: # a sign-out from here on waits with its clean-up, so it also deletes what this saves
            previous = self.username
            if not self.app.call_from_thread(self._sign_in, url, username, key):
                raise LinkExpired
            if previous not in ("", username):
                self._delete_key(previous)
            saved = self._save_key(username, key)
            self._delete_plays_except(username)
        return saved
    def _sign_in(self, url: str, username: str, key: str) -> bool:
        """Runs on the UI thread, as sign_out does. Returns whether the link still counts: a sign-out meanwhile wins."""
        if url not in self._links:
            return False
        self.app.cf.last_fm_user = username
        self.app.cf.last_fm = True
        self._session, self._loaded, self._key_refused = (username, key), True, False
        logger.info("Signed in to last.fm")
        return True
    def sign_out(self) -> None:
        """Forget the account. Returns at once: its session key and unsent plays are deleted in the background."""
        username = self.username
        self._links.clear() # a sign-in still under way must not bring an account back
        self.app.cf.last_fm_user = ""
        self.app.cf.last_fm = False
        self._session, self._loaded = None, True
        if username:
            Thread(target=self._clean_up, args=(username,), daemon=True).start()
    def _clean_up(self, username: str) -> None:
        with self._lock:
            if username != self.username: # else they signed in again already, and the key is the new one
                self._delete_key(username)
            self._delete_plays_except(self.username)
    def _delete_plays_except(self, username: str) -> None:
        try:
            self.app.library.delete_scrobbles_except(username)
        except sqlite3.Error as e: # an import locks the database. The plays left are never sent: only the current user's are
            logger.warning(f"Kept the unsent scrobbles of a signed-out user: {e}")
    # the session key
    def load_session(self) -> None:
        """Read the session key from the keychain, once at launch. Until then a user name counts as signed in."""
        username, key = self.username, None
        if username:
            with _keychain_errors("read"):
                key = self._get_keychain().get_password(SERVICE, username)
        with self._lock: # not while a sign-in sets the same fields
            if not self._loaded: # else the user signed in or out meanwhile
                self._session, self._loaded = (username, key) if key else None, True
    def _save_key(self, username: str, key: str) -> bool:
        with _keychain_errors("save"):
            self._get_keychain().set_password(SERVICE, username, key)
            return self._get_keychain().get_password(SERVICE, username) == key # keyring's null backend keeps nothing and raises nothing
        return False
    def _delete_key(self, username: str) -> None:
        with _keychain_errors("delete"):
            self._get_keychain().delete_password(SERVICE, username)
    def _get_keychain(self):
        return _system_keychain() if self._keychain is None else self._keychain
