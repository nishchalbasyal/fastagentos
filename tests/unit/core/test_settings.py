from pathlib import Path

import pytest
import sqlalchemy.engine

from agentos.core.errors import ConfigurationError
from agentos.core.settings import Settings, load_settings


def test_url_assembled_from_parts(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    s = Settings(_env_file=None)
    assert s.database_url() == "postgresql+psycopg://agentos:pw@127.0.0.1:55432/agentos"


def test_population_by_field_name(clean_env: None) -> None:
    s = Settings(_env_file=None, postgres_password="x")
    assert s.database_url() == "postgresql+psycopg://agentos:x@127.0.0.1:55432/agentos"


def test_empty_values_mean_unset(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = tmp_path / ".env"
    env.write_text("POSTGRES_PASSWORD=pw\nAGENTOS_DATABASE_URL=\nAGENTOS_HOME=\n")
    s = Settings(_env_file=env)
    assert s.database_url().startswith("postgresql+psycopg://agentos:pw@127.0.0.1:55432/")
    assert s.home == Path("~/.agentos").expanduser()


def test_home_is_expanded_and_absolute(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_HOME", "~/somewhere")
    s = Settings(_env_file=None)
    assert s.home == Path("~/somewhere").expanduser()
    assert s.home.is_absolute()


def test_password_is_percent_encoded(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = "p@ss/w:rd#%"
    monkeypatch.setenv("POSTGRES_PASSWORD", raw)
    url = Settings(_env_file=None).database_url()
    assert sqlalchemy.engine.make_url(url).password == raw


def test_override_wins_and_is_normalised(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "ignored")
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgresql://u:p@localhost:5432/db")
    expected = "postgresql+psycopg://u:p@localhost:5432/db"
    assert Settings(_env_file=None).database_url() == expected


def test_postgres_scheme_is_normalised(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgres://u:p@localhost:5432/db")
    expected = "postgresql+psycopg://u:p@localhost:5432/db"
    assert Settings(_env_file=None).database_url() == expected


def test_psycopg_scheme_is_accepted(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql+psycopg://u:p@localhost:5432/db"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    assert Settings(_env_file=None).database_url() == url


def test_other_drivers_rejected(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    with pytest.raises(ConfigurationError):
        Settings(_env_file=None).database_url()


def test_remote_host_requires_tls(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgresql://u:p@db.example.com/agentos")
    with pytest.raises(ConfigurationError, match="sslmode"):
        Settings(_env_file=None).database_url()


@pytest.mark.parametrize("mode", ["require", "verify-ca", "verify-full"])
def test_remote_host_with_strict_sslmode_is_accepted(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    url = f"postgresql+psycopg://u:p@db.example.com/agentos?sslmode={mode}"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    assert Settings(_env_file=None).database_url() == url


@pytest.mark.parametrize("mode", ["disable", "allow", "prefer"])
def test_remote_host_with_weak_sslmode_is_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", f"postgresql://u:p@db.example.com/a?sslmode={mode}")
    with pytest.raises(ConfigurationError, match="sslmode"):
        Settings(_env_file=None).database_url()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]", ""])
def test_loopback_hosts_need_no_sslmode(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    url = f"postgresql+psycopg://u:p@{host}/agentos"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    assert Settings(_env_file=None).database_url() == url


def test_remote_db_host_from_parts_requires_tls(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv("AGENTOS_DB_HOST", "db.example.com")
    with pytest.raises(ConfigurationError, match="sslmode"):
        Settings(_env_file=None).database_url()


def test_missing_password_is_a_configuration_error(clean_env: None) -> None:
    with pytest.raises(ConfigurationError, match=r"scripts/init-env\.sh"):
        Settings(_env_file=None).database_url()


def test_repr_hides_secrets(clean_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "hunter2-secret")
    monkeypatch.setenv("AGENTOS_DATABASE_URL", "postgresql://u:other-secret@localhost/db")
    s = Settings(_env_file=None)
    assert "hunter2-secret" not in repr(s)
    assert "other-secret" not in repr(s)


def test_invalid_port_message_names_variable_not_value(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # load_settings() reads ./.env: never the developer's
    monkeypatch.setenv("AGENTOS_API_PORT", "99999")
    with pytest.raises(ConfigurationError, match="AGENTOS_API_PORT") as info:
        load_settings()
    assert "99999" not in str(info.value)


@pytest.mark.parametrize("name", ["AGENTOS_DB_PORT", "AGENTOS_GATEWAY_PORT"])
def test_all_ports_are_range_checked(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(name, "0")
    with pytest.raises(ConfigurationError, match=name):
        load_settings()


def test_load_settings_reads_env(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTOS_API_PORT", "12345")
    assert load_settings().api_port == 12345


def test_unrelated_home_variable_is_not_read(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "elsewhere"))
    s = Settings(_env_file=None)
    assert s.home == (tmp_path / "elsewhere" / ".agentos").absolute()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@ss:SECRETFRAG@localhost/db",  # raw @ then ':' -> bad port
        "postgresql://u:SECRETFRAG@ss@localhost/db",  # raw @ -> host "ss@localhost"
        "postgresql://u:SECRETFRAG@localhost:notaport/db",
        "postgresql://u:SECRETFRAG@localhost:99999/db",
    ],
)
def test_malformed_override_is_a_configuration_error_without_leaking(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    with pytest.raises(ConfigurationError) as info:
        Settings(_env_file=None).database_url()
    message = str(info.value)
    assert "SECRETFRAG" not in message
    assert "localhost" not in message
    assert info.value.__cause__ is None


@pytest.mark.parametrize("password", ["p:w", "p/w"])
def test_colon_and_slash_in_override_password_round_trip(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    # SQLAlchemy (and so the driver) accepts these raw; the guard must agree with it.
    monkeypatch.setenv("AGENTOS_DATABASE_URL", f"postgresql://u:{password}@localhost/db")
    url = Settings(_env_file=None).database_url()
    assert sqlalchemy.engine.make_url(url).password == password


@pytest.mark.parametrize(
    "query",
    [
        "host=db.example.com",
        "hostaddr=203.0.113.7",
        "host=/var/run/postgresql&hostaddr=203.0.113.7",
    ],
)
def test_host_query_parameter_requires_tls(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", f"postgresql://u:p@/db?{query}")
    with pytest.raises(ConfigurationError, match="sslmode"):
        Settings(_env_file=None).database_url()


def test_host_query_parameter_with_tls_or_socket_directory_is_accepted(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    secure = "postgresql+psycopg://u:p@/db?host=db.example.com&sslmode=require"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", secure)
    assert Settings(_env_file=None).database_url() == secure
    socket_dir = "postgresql+psycopg://u:p@/db?host=/var/run/postgresql"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", socket_dir)
    assert Settings(_env_file=None).database_url() == socket_dir
