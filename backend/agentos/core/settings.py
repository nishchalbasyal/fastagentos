"""Runtime settings, read from the environment and an optional `.env` file."""

from pathlib import Path
from typing import Any
from urllib.parse import quote

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

from agentos.core.errors import ConfigurationError

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", ""})
_STRICT_SSLMODES = frozenset({"require", "verify-ca", "verify-full"})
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

    @field_validator("home")
    @classmethod
    def _expand_home(cls, value: Path) -> Path:
        return value.expanduser().absolute()

    def database_url(self) -> str:
        """The full `postgresql+psycopg://` URL, including the password. Never log it."""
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
    def _normalise(url: str) -> str:
        scheme, sep, rest = url.partition("://")
        if not sep or scheme not in _ACCEPTED_SCHEMES:
            raise ConfigurationError(
                "AGENTOS_DATABASE_URL must start with postgresql://, postgres:// "
                f"or {_DRIVER_SCHEME}://."
            )
        return f"{_DRIVER_SCHEME}://{rest}"

    @staticmethod
    def _parse(url: str) -> URL:
        """Parse with the parser the driver uses, so the guard and the driver agree."""
        try:
            parsed = make_url(url)
            port = parsed.port  # a bad port fails here, not later inside the driver
            if port is not None and not 1 <= port <= 65535:
                raise ValueError
        except Exception:
            raise ConfigurationError(
                "AGENTOS_DATABASE_URL is not a valid URL; percent-encode special "
                "characters in the user name and password."
            ) from None
        return parsed

    @staticmethod
    def _check_tls(parsed: URL) -> None:
        hosts: list[str] = [parsed.host or ""]
        for key in ("host", "hostaddr"):
            value = parsed.query.get(key, ())
            for item in (value,) if isinstance(value, str) else value:
                hosts.extend(item.split(","))
        # A leading "/" is a Unix socket directory, which is local.
        remote = any(
            host.lower() not in _LOOPBACK_HOSTS and not host.startswith("/") for host in hosts
        )
        if not remote:
            return
        modes = parsed.query.get("sslmode", ())
        for mode in (modes,) if isinstance(modes, str) else modes:
            if mode in _STRICT_SSLMODES:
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
