"""Runtime settings, read from the environment and an optional `.env` file."""

import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

from agentos.core.errors import ConfigurationError

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
# libpq variables that can redirect the connection target; refused whatever their value.
_LIBPQ_REDIRECT_ENV = ("PGHOST", "PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")
_STRICT_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})
_PLAIN_KEY = re.compile(r"[a-z_]+")
# SQLAlchemy's own userinfo pattern (engine/url.py `_parse_url`).
_USERINFO = re.compile(r"[^:/]*(?::[^@]*)?@")
_DB_HOST_FORBIDDEN = re.compile(r"[/?#@,\s]")
# Printable ASCII only (U+0020-U+007E). psycopg quotes a conninfo value when Python's `\s`
# matches, but libpq splits on libc isspace(), which on some locales also matches the 0xA0
# byte inside characters such as U+00E0; such a value would become a new keyword.
_NOT_PRINTABLE_ASCII = re.compile(r"[^\x20-\x7e]")
_DRIVER_SCHEME = "postgresql+psycopg"
_ACCEPTED_SCHEMES = ("postgresql", "postgres", _DRIVER_SCHEME)


def _default_home() -> Path:
    return Path("~/.agentos").expanduser().absolute()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
        populate_by_name=True,
        case_sensitive=True,
    )

    postgres_user: str = Field("agentos", validation_alias="POSTGRES_USER")
    postgres_db: str = Field("agentos", validation_alias="POSTGRES_DB")
    postgres_password: SecretStr | None = Field(None, validation_alias="POSTGRES_PASSWORD")
    db_host: str = Field("127.0.0.1", validation_alias="AGENTOS_DB_HOST")
    db_port: int = Field(55432, ge=1, le=65535, validation_alias="AGENTOS_DB_PORT")
    database_url_override: SecretStr | None = Field(None, validation_alias="AGENTOS_DATABASE_URL")
    home: Path = Field(default_factory=_default_home, validation_alias="AGENTOS_HOME")
    api_port: int = Field(58780, ge=1, le=65535, validation_alias="AGENTOS_API_PORT")
    gateway_port: int = Field(58787, ge=1, le=65535, validation_alias="AGENTOS_GATEWAY_PORT")

    @field_validator("db_host")
    @classmethod
    def _check_db_host(cls, value: str) -> str:
        if _DB_HOST_FORBIDDEN.search(value) or _NOT_PRINTABLE_ASCII.search(value):
            raise ValueError("invalid host")
        return value

    @field_validator("postgres_user", "postgres_db")
    @classmethod
    def _check_ascii_text(cls, value: str) -> str:
        if _NOT_PRINTABLE_ASCII.search(value):
            raise ValueError("must be printable ASCII")
        return value

    @field_validator("postgres_password")
    @classmethod
    def _check_ascii_password(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and _NOT_PRINTABLE_ASCII.search(value.get_secret_value()):
            raise ValueError("must be printable ASCII")
        return value

    @field_validator("home")
    @classmethod
    def _expand_home(cls, value: Path) -> Path:
        return value.expanduser().absolute()

    def database_url(self) -> str:
        """The full `postgresql+psycopg://` URL, including the password. Never log it."""
        self._check_libpq_environment()
        if self.database_url_override is not None:
            url = self._normalise(self.database_url_override.get_secret_value())
        else:
            if self.postgres_password is None:
                raise ConfigurationError(
                    "POSTGRES_PASSWORD is not set. Run scripts/init-env.sh to create .env, "
                    "or set AGENTOS_DATABASE_URL."
                )
            user = quote(self.postgres_user, safe="")
            password = quote(self.postgres_password.get_secret_value(), safe="")
            host = f"[{self.db_host}]" if ":" in self.db_host else self.db_host
            db = quote(self.postgres_db, safe="")
            url = f"{_DRIVER_SCHEME}://{user}:{password}@{host}:{self.db_port}/{db}"
        self._check_tls(self._parse(url))
        return url

    @staticmethod
    def _check_libpq_environment() -> None:
        present = sorted(name for name in _LIBPQ_REDIRECT_ENV if name in os.environ)
        if present:
            action = "unset it" if len(present) == 1 else "unset them"
            raise ConfigurationError(
                f"{', '.join(present)} can redirect the database connection past the TLS "
                f"check; {action} and put the host in AGENTOS_DATABASE_URL or AGENTOS_DB_HOST."
            )

    @staticmethod
    def _normalise(url: str) -> str:
        scheme, sep, rest = url.partition("://")
        if not sep or scheme not in _ACCEPTED_SCHEMES:
            raise ConfigurationError(
                "AGENTOS_DATABASE_URL must start with postgresql://, postgres:// "
                f"or {_DRIVER_SCHEME}://."
            )
        return f"{_DRIVER_SCHEME}://{rest}"

    @staticmethod
    def _as_list(value: str | tuple[str, ...]) -> list[str]:
        return [value] if isinstance(value, str) else list(value)

    @staticmethod
    def _query_values(parsed: URL, key: str) -> list[str]:
        return Settings._as_list(parsed.query.get(key, ()))

    @staticmethod
    def _parse(url: str) -> URL:
        """Parse with the parser the driver uses, so the guard and the driver agree.

        Every rejection here is fragment-free: it never repeats any part of the URL.
        """
        invalid = ConfigurationError(
            "AGENTOS_DATABASE_URL is not a valid URL; percent-encode special "
            "characters in the user name and password."
        )
        # Checked first, so a non-ASCII value never produces a different, partial error.
        ascii_only = ConfigurationError(
            "AGENTOS_DATABASE_URL may contain only printable ASCII characters "
            "(U+0020\u2013U+007E), raw or percent-encoded."
        )
        if _NOT_PRINTABLE_ASCII.search(url):
            raise ascii_only
        # SQLAlchemy ends the password at the first raw "@"; a second one leaves password
        # text in the host, path or query, which the driver would then print.
        if url.partition("://")[2].count("@") > 1:
            raise invalid
        try:
            parsed = make_url(url)
            port = parsed.port  # a bad port fails here, not later inside the driver
            if port is not None and not 1 <= port <= 65535:
                raise ValueError
        except Exception:
            raise invalid from None
        # Locate the raw query the way SQLAlchemy does: skip the userinfo, then the first "?".
        rest = url.partition("://")[2]
        userinfo = _USERINFO.match(rest)
        after_userinfo = rest[userinfo.end() if userinfo else 0 :]
        raw_query = after_userinfo.partition("?")[2]
        # SQLAlchemy drops blank values, so read the raw query to see every parameter name.
        raw_pairs = parse_qsl(raw_query, keep_blank_values=True)
        decoded = [parsed.username, parsed.password, parsed.host, parsed.database]
        decoded += [item for value in parsed.query.values() for item in Settings._as_list(value)]
        decoded += [value for _, value in raw_pairs]
        if any(_NOT_PRINTABLE_ASCII.search(item) for item in decoded if item):
            raise ascii_only
        # Check the raw database segment: a percent-encoded "@" or ":" is a legitimate name.
        raw_db = after_userinfo.partition("?")[0].partition("/")[2]
        if "@" in (parsed.host or "") or "@" in raw_db or ":" in raw_db:
            raise invalid
        if "@" in rest and parsed.username is None:
            raise invalid
        for key in ("host", "hostaddr"):
            if any("@" in item for item in Settings._query_values(parsed, key)):
                raise invalid
        raw_keys = {key for key, _ in raw_pairs}
        keys = raw_keys | set(parsed.query)
        # libpq ignores whitespace around a keyword and a later duplicate wins, so a key
        # like "+sslmode" would override a checked value; accept plain keywords only.
        if not all(_PLAIN_KEY.fullmatch(key) for key in keys):
            raise ConfigurationError(
                "AGENTOS_DATABASE_URL has a query parameter name that is not a plain "
                "lowercase libpq keyword (letters and underscores only)."
            )
        for key in ("service", "servicefile"):
            if key in keys:
                raise ConfigurationError(
                    f"The {key} parameter is not allowed in AGENTOS_DATABASE_URL: it would "
                    "take the host and TLS settings from a service file."
                )
        return parsed

    @staticmethod
    def _check_tls(parsed: URL) -> None:
        netloc_hosts = parsed.host.split(",") if parsed.host else []
        query_hosts = [
            item
            for key in ("host", "hostaddr")
            for value in Settings._query_values(parsed, key)
            for item in value.split(",")
        ]
        named = netloc_hosts or [
            item for value in Settings._query_values(parsed, "host") for item in value.split(",")
        ]
        # An empty entry means "libpq default", i.e. PGHOST or the local socket.
        if not named or any(not item for item in (*netloc_hosts, *query_hosts)):
            raise ConfigurationError(
                "AGENTOS_DATABASE_URL must name the database host, with no empty entries."
            )
        # A leading "/" is a Unix socket directory, which is local.
        remote = any(
            host.lower() not in _LOOPBACK_HOSTS and not host.startswith("/")
            for host in (*netloc_hosts, *query_hosts)
        )
        if not remote:
            return
        modes = Settings._query_values(parsed, "sslmode")
        if modes and all(mode in _STRICT_SSLMODES for mode in modes):
            return
        raise ConfigurationError(
            "A database on a remote host requires TLS: put sslmode=require, "
            "verify-ca or verify-full in AGENTOS_DATABASE_URL."
        )


def _variable_name(loc: tuple[Any, ...]) -> str:
    key = str(loc[0]) if loc else "settings"
    field = Settings.model_fields.get(key)
    if field is not None and isinstance(field.validation_alias, str):
        return field.validation_alias
    return key


def load_settings() -> Settings:
    """Read the environment and `.env` in the current directory.

    Validation failures raise ConfigurationError naming the variable, never its value.
    """
    try:
        return Settings()
    except ValidationError as exc:
        problems = sorted({_variable_name(err["loc"]) for err in exc.errors()})
        raise ConfigurationError(f"Invalid configuration: {', '.join(problems)}") from None
