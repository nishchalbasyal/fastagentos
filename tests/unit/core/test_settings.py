import os
from pathlib import Path
from typing import Any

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


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "[::1]"])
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
    with pytest.raises(ConfigurationError, match="not a valid URL") as info:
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


URL_ERROR = "not a valid URL"
_PG_NAMES = ("PGHOST", "PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")


def _database_url_error(monkeypatch: pytest.MonkeyPatch, url: str) -> str:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    with pytest.raises(ConfigurationError) as info:
        Settings(_env_file=None).database_url()
    assert info.value.__cause__ is None
    return str(info.value)


@pytest.mark.parametrize(
    ("url", "fragments"),
    [
        # R19: SQLAlchemy ends the password at the first raw "@".
        ("postgresql://u:SECRET@FRAGq7@db.example.com/db?sslmode=require", ("SECRET", "FRAGq7")),
        ("postgresql://u:SECRET@FRAGq7/AGq7@db.example.com/db?sslmode=require", ("FRAGq7",)),
        ("postgresql://u:SECRET@FRAGq7?x@db.example.com/db&sslmode=require", ("FRAGq7",)),
        ("postgresql://u:SECRET@/db?host=FRAGq7@db.example.com&sslmode=require", ("FRAGq7",)),
        ("postgresql://u:SECRET@/db?hostaddr=FRAGq7@203.0.113.7&sslmode=require", ("FRAGq7",)),
        (
            "postgresql://u:SECRET@db.example.com/db?hostaddr=FRAGq7@1.2.3.4&sslmode=require",
            ("FRAGq7",),
        ),
    ],
)
def test_raw_at_sign_is_rejected_by_the_url_guard(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str, fragments: tuple[str, ...]
) -> None:
    message = _database_url_error(monkeypatch, url)
    assert URL_ERROR in message
    for fragment in ("SECRET", *fragments, "example.com"):
        assert fragment not in message


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@/db",
        "postgresql://u:p@/db?sslmode=require",
        "postgresql://u:p@/db?host=&sslmode=require",
        "postgresql://u:p@/db?hostaddr=203.0.113.7&sslmode=require",
        "postgresql://u:p@localhost,/db",
        "postgresql://u:p@,localhost/db",
        "postgresql://u:p@/db?host=db.example.com,&sslmode=require",
        "postgresql://u:p@localhost/db?hostaddr=,203.0.113.7&sslmode=require",
    ],
)
def test_url_must_name_its_host(clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    message = _database_url_error(monkeypatch, url)
    assert "must name the database host" in message
    assert "203.0.113.7" not in message
    assert "example.com" not in message


@pytest.mark.parametrize(
    "query", ["service=SVCq7", "service=", "servicefile=/tmp/SVCq7", "servicefile="]
)
def test_service_query_parameters_are_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    message = _database_url_error(monkeypatch, f"postgresql://u:p@localhost/db?{query}")
    assert "service" in message
    assert "SVCq7" not in message


@pytest.mark.parametrize("name", _PG_NAMES)
@pytest.mark.parametrize("value", ["VALq7.example.com", ""])
@pytest.mark.parametrize(
    ("key", "val"),
    [("AGENTOS_DATABASE_URL", "postgresql://u:p@localhost/db"), ("POSTGRES_PASSWORD", "pw")],
)
def test_libpq_redirecting_env_vars_are_refused(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, name: str, value: str, key: str, val: str
) -> None:
    monkeypatch.setenv(name, value)
    monkeypatch.setenv(key, val)
    with pytest.raises(ConfigurationError) as info:
        Settings(_env_file=None).database_url()
    assert name in str(info.value)
    assert "VALq7" not in str(info.value)


def test_env_var_refusal_names_every_variable_sorted_and_does_not_mutate_environ(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv("PGSERVICE", "VALq7")
    monkeypatch.setenv("PGHOST", "VALq7")
    with pytest.raises(ConfigurationError) as info:
        Settings(_env_file=None).database_url()
    assert "PGHOST, PGSERVICE" in str(info.value)
    assert "PGHOSTADDR" not in str(info.value)
    assert os.environ["PGHOST"] == "VALq7"
    assert os.environ["PGSERVICE"] == "VALq7"


@pytest.fixture
def libpq_env_set(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _PG_NAMES:
        monkeypatch.setenv(name, "x")


def test_clean_env_drops_libpq_redirecting_variables(
    libpq_env_set: None, clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in _PG_NAMES:
        assert name not in os.environ
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    assert Settings(_env_file=None).database_url().startswith("postgresql+psycopg://")


@pytest.mark.parametrize(
    "query",
    [
        "sslmode=require&sslmode=disable",
        "sslmode=disable&sslmode=require",
        "sslmode=require&sslmode=prefer",
    ],
)
def test_every_repeated_sslmode_must_be_strict(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, query: str
) -> None:
    message = _database_url_error(monkeypatch, f"postgresql://u:p@db.example.com/db?{query}")
    assert "sslmode" in message


def test_repeated_strict_sslmodes_are_accepted(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "postgresql+psycopg://u:p@db.example.com/db?sslmode=require&sslmode=verify-full"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    assert Settings(_env_file=None).database_url() == url


PLAIN_KEY_ERROR = "plain lowercase libpq keyword"


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u:p@203.0.113.7/db?sslmode=require&+sslmode=disable",
        "postgresql://u:p@203.0.113.7/db?sslmode=require&sslmode%20=disable",
        "postgresql://u:p@203.0.113.7/db?sslmode=require&%09sslmode=disable",
        "postgresql://u:p@203.0.113.7/db?sslmode=require&application_name%3Dz%20sslmode=disable",
        "postgresql://u:p@/db?host=/var/run/postgresql&+hostaddr=203.0.113.7",
        "postgresql://u:p@/db?host=/var/run/postgresql&%20hostaddr=203.0.113.7",
        "postgresql://u:p@/db?host=/var/run/postgresql&+service=SVCq7",
        "postgresql://u:p@127.0.0.1/db?+hostaddr=203.0.113.7",
        "postgresql://u:p@127.0.0.1/db?SSLMODE=disable",
    ],
)
def test_query_keys_must_be_plain_libpq_keywords(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    message = _database_url_error(monkeypatch, url)
    assert PLAIN_KEY_ERROR in message
    for fragment in ("203.0.113.7", "SVCq7", "disable"):
        assert fragment not in message


@pytest.mark.parametrize("key", ["service", "servicefile"])
@pytest.mark.parametrize(
    "authority",
    ["u:p?w@/db", "u?x:p@localhost/db", "u:p?w@127.0.0.1/d"],
)
def test_service_is_found_after_a_raw_question_mark_in_the_credentials(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, key: str, authority: str
) -> None:
    sep = "&host=/var/run/postgresql" if authority.endswith("/db") else ""
    message = _database_url_error(monkeypatch, f"postgresql://{authority}?{key}=SVCq7{sep}")
    assert f"The {key} parameter is not allowed" in message
    assert "SVCq7" not in message


def test_password_in_the_database_name_is_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "postgresql://us/er:SECRETq7@db.example.com/db?sslmode=require"
    message = _database_url_error(monkeypatch, url)
    assert URL_ERROR in message
    assert "SECRETq7" not in message


@pytest.mark.parametrize(
    "host",
    [
        "localhost/db",
        "localhost/db?+hostaddr=203.0.113.7&x=",
        "a?b",
        "a#b",
        "a@b",
        "a,b",
        "a b",
        ",",
    ],
)
def test_db_host_variable_cannot_inject_url_structure(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv("AGENTOS_DB_HOST", host)
    with pytest.raises(ConfigurationError, match="AGENTOS_DB_HOST") as info:
        load_settings()
    assert "203.0.113.7" not in str(info.value)
    assert host not in str(info.value)


@pytest.mark.parametrize("host", ["::1", "fe80::1%eth0", "db.example.com", "127.0.0.1"])
def test_db_host_variable_accepts_hosts_and_zone_ids(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv("AGENTOS_DB_HOST", host)
    load_settings()


def test_env_var_refusal_says_unset_them_for_several(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv("PGHOST", "x")
    with pytest.raises(ConfigurationError, match="unset it"):
        Settings(_env_file=None).database_url()
    monkeypatch.setenv("PGSERVICE", "x")
    with pytest.raises(ConfigurationError, match="unset them"):
        Settings(_env_file=None).database_url()


ASCII_ERROR = (
    "AGENTOS_DATABASE_URL may contain only printable ASCII characters "
    "(U+0020\u2013U+007E), raw or percent-encoded."
)
_SOCKET = "postgresql://u:p@/db?host=/var/run/postgresql"
_LEAK_FRAGMENTS = ("SECRETq7", "203.0.113.7", "SVCq7", "hostaddr", "sslmode=disable", "\u00e0")


@pytest.mark.parametrize(
    "url",
    [
        # V1: a value that libpq would split into a new keyword (hostaddr).
        f"{_SOCKET}&application_name=x%C3%A0hostaddr%3D203.0.113.7",
        f"{_SOCKET}&application_name=x%C4%A0hostaddr%3D203.0.113.7",
        # V2: sslmode downgrade on a remote host, percent-encoded and raw.
        "postgresql://u:p@203.0.113.7/db?sslmode=require&application_name=x%C3%A0sslmode%3Ddisable",
        "postgresql://u:p@203.0.113.7/db?sslmode=require&application_name=x\u00e0sslmode%3Ddisable",
        # V3: service smuggled through options.
        f"{_SOCKET}&options=x%E2%80%A0service%3DSVCq7",
        # V4: the same split in the database name, user and password.
        "postgresql://u:p@/d%C3%A0hostaddr%3D203.0.113.7?host=/var/run/postgresql",
        "postgresql://u%C3%A0hostaddr%3D203.0.113.7:p@/db?host=/var/run/postgresql",
        "postgresql://u:SECRETq7%C3%A0hostaddr%3D203.0.113.7@/db?host=/var/run/postgresql",
        # Raw non-ASCII in the host, the user and the password.
        "postgresql://u:p@db\u00e0.example.com/db?sslmode=require",
        "postgresql://u\u00e0:p@127.0.0.1/db",
        "postgresql://u:SECRETq7\u00e0tailq7@127.0.0.1/db",
    ],
)
def test_non_ascii_values_are_rejected_without_a_fragment(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    message = _database_url_error(monkeypatch, url)
    assert message == ASCII_ERROR
    for fragment in _LEAK_FRAGMENTS:
        assert fragment not in message


@pytest.mark.parametrize("code", ["%00", "%09", "%0A", "%0D", "%1F", "%7F"])
@pytest.mark.parametrize(
    "template",
    [
        "postgresql://u:p@127.0.0.1/db?application_name=x{c}y",
        "postgresql://u:SECRETq7{c}tailq7@127.0.0.1/db",
        "postgresql://u:p@127.0.0.1/d{c}b",
        "postgresql://u{c}x:p@127.0.0.1/db",
    ],
)
def test_control_characters_are_rejected_percent_encoded(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, template: str, code: str
) -> None:
    message = _database_url_error(monkeypatch, template.format(c=code))
    assert message == ASCII_ERROR
    assert "SECRETq7" not in message
    assert "tailq7" not in message


@pytest.mark.parametrize("raw", ["\t", "\n", "\r", "\x1f", "\x7f"])
def test_raw_control_characters_are_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    for url in (
        f"postgresql://u:p@127.0.0.1/db?application_name=x{raw}y",
        f"postgresql://u:SECRETq7{raw}tailq7@127.0.0.1/db",
        f"postgresql://u:p@127.0.0.1/d{raw}b",
    ):
        message = _database_url_error(monkeypatch, url)
        assert message == ASCII_ERROR
        assert "SECRETq7" not in message


def test_ascii_space_in_a_value_stays_allowed(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "postgresql+psycopg://u:p@127.0.0.1/db?options=-c%20search_path%3Dx"
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    assert Settings(_env_file=None).database_url() == url


def test_ascii_check_comes_before_the_tls_and_key_checks(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    for url in (
        "postgresql://u:p@203.0.113.7/db?sslmode=disable&application_name=\u00e0",
        "postgresql://u:p@127.0.0.1/db?+service=SVCq7&application_name=\u00e0",
    ):
        assert _database_url_error(monkeypatch, url) == ASCII_ERROR


@pytest.mark.parametrize(
    "name", ["POSTGRES_PASSWORD", "POSTGRES_USER", "POSTGRES_DB", "AGENTOS_DB_HOST"]
)
@pytest.mark.parametrize(
    "value", ["SECRETq7\u00e0tailq7", "SECRETq7\x1ftailq7", "SECRETq7\x7ftailq7"]
)
def test_composed_variables_reject_non_ascii_and_control_characters(
    clean_env: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    monkeypatch.setenv(name, value)
    with pytest.raises(ConfigurationError) as info:
        load_settings()
    message = str(info.value)
    assert message == f"Invalid configuration: {name}"
    assert "SECRETq7" not in message
    assert "tailq7" not in message
    assert info.value.__cause__ is None


@pytest.mark.parametrize(
    "kwargs",
    [
        {"postgres_password": "SECRETq7\u00e0tailq7"},
        {"postgres_user": "SECRETq7\u00e0tailq7"},
        {"postgres_db": "SECRETq7\u00e0tailq7"},
        {"db_host": "SECRETq7\u00e0tailq7"},
    ],
)
def test_direct_settings_construction_rejects_non_ascii(
    clean_env: None, kwargs: dict[str, Any]
) -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None, **kwargs)
    assert "SECRETq7" not in str(info.value.errors()[0]["msg"])


def test_composed_url_still_passes_through_the_url_guard(
    clean_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pw")
    # model_construct skips the validators, so only the URL guard can catch this.
    settings = Settings.model_construct(
        postgres_user="agentos",
        postgres_db="agentos",
        postgres_password=Settings(_env_file=None).postgres_password,
        db_host="127.0.0.1",
        db_port=55432,
        database_url_override=None,
    )
    object.__setattr__(settings, "postgres_user", "u\u00e0")
    with pytest.raises(ConfigurationError) as info:
        settings.database_url()
    assert str(info.value) == ASCII_ERROR


@pytest.mark.parametrize(
    ("url", "database"),
    [
        ("postgresql://u:p@db.example.com/my%40db?sslmode=require", "my@db"),
        ("postgresql://u:p@db.example.com/my%3Adb?sslmode=require", "my:db"),
        ("postgresql://u:p@127.0.0.1/my%40db", "my@db"),
    ],
)
def test_percent_encoded_at_and_colon_in_the_database_name_are_accepted(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str, database: str
) -> None:
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    out = Settings(_env_file=None).database_url()
    assert sqlalchemy.engine.make_url(out).database == database


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://us/er:SECRETq7?sslmode=require",
        "postgresql://u:p@db.example.com/er:SECRETq7?sslmode=require",
        "postgresql://u:p@db.example.com/my@db?sslmode=require",
    ],
)
def test_raw_at_or_colon_in_the_database_path_is_rejected(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    message = _database_url_error(monkeypatch, url)
    assert URL_ERROR in message
    assert "SECRETq7" not in message
    assert "er:" not in message


_DB_USER = {"user": "u", "password": "p"}
_LEGITIMATE = [
    (
        "postgresql://u:p@/db?host=/var/run/postgresql",
        {**_DB_USER, "dbname": "db", "host": "/var/run/postgresql"},
    ),
    (
        "postgresql://u:p@db.example.com/db?sslmode=require",
        {**_DB_USER, "dbname": "db", "host": "db.example.com", "sslmode": "require"},
    ),
    (
        "postgresql://u:p@db.example.com/db?sslmode=verify-full&application_name=my_app"
        "&connect_timeout=10",
        {
            **_DB_USER,
            "dbname": "db",
            "host": "db.example.com",
            "sslmode": "verify-full",
            "application_name": "my_app",
            "connect_timeout": "10",
        },
    ),
    (
        "postgresql://u:p%2Fw%3Ax%3Fy@db.example.com/db?sslmode=require",
        {
            "user": "u",
            "password": "p/w:x?y",
            "dbname": "db",
            "host": "db.example.com",
            "sslmode": "require",
        },
    ),
    (
        "postgresql://u:p%40w@db.example.com/db?sslmode=require",
        {
            "user": "u",
            "password": "p@w",
            "dbname": "db",
            "host": "db.example.com",
            "sslmode": "require",
        },
    ),
    (
        "postgresql://u:p@localhost:55432/db",
        {**_DB_USER, "dbname": "db", "host": "localhost", "port": "55432"},
    ),
    (
        "postgresql://u:p@[::1]:55432/db",
        {**_DB_USER, "dbname": "db", "host": "::1", "port": "55432"},
    ),
    (
        "postgresql://u:p@/db?host=db.example.com&sslmode=require",
        {**_DB_USER, "dbname": "db", "host": "db.example.com", "sslmode": "require"},
    ),
    (
        "postgresql://u:p@db.example.com/db?sslmode=require&target_session_attrs=read-write",
        {
            **_DB_USER,
            "dbname": "db",
            "host": "db.example.com",
            "sslmode": "require",
            "target_session_attrs": "read-write",
        },
    ),
    (
        "postgresql://u:p@/db?host=/var/run/postgresql&options=-c%20search_path%3Dx",
        {
            **_DB_USER,
            "dbname": "db",
            "host": "/var/run/postgresql",
            "options": "-c search_path=x",
        },
    ),
    (
        "postgresql://u:p@db.example.com/my%40db?sslmode=require",
        {**_DB_USER, "dbname": "my@db", "host": "db.example.com", "sslmode": "require"},
    ),
    (
        "postgresql://u:p@db.example.com/my%3Adb?sslmode=require",
        {**_DB_USER, "dbname": "my:db", "host": "db.example.com", "sslmode": "require"},
    ),
]


def _libpq_final(url: str) -> list[dict[str, str]]:
    """What libpq itself would parse, via psycopg's own conninfo path (no network, no DB)."""
    from psycopg import _conninfo_attempts, pq
    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    from sqlalchemy import create_engine

    parsed = sqlalchemy.engine.make_url(url)
    _, kwargs = create_engine(url).dialect.create_connect_args(parsed)
    kwargs = {key: value for key, value in kwargs.items() if key != "context"}
    results = []
    for attempt in _conninfo_attempts.split_attempts(  # type: ignore[attr-defined]
        conninfo_to_dict("", **kwargs)
    ):
        conninfo = make_conninfo("", **attempt)
        results.append(
            {
                option.keyword.decode(): option.val.decode()
                for option in pq.Conninfo.parse(conninfo.encode())
                if option.val is not None
            }
        )
    return results


@pytest.mark.parametrize(("url", "expected"), _LEGITIMATE)
def test_guard_and_libpq_agree_on_accepted_urls(
    clean_env: None, monkeypatch: pytest.MonkeyPatch, url: str, expected: dict[str, str]
) -> None:
    pytest.importorskip("psycopg.pq")
    monkeypatch.setenv("AGENTOS_DATABASE_URL", url)
    accepted = Settings(_env_file=None).database_url()
    (final,) = _libpq_final(accepted)
    assert final == expected
    assert "hostaddr" not in final
    assert "service" not in final
