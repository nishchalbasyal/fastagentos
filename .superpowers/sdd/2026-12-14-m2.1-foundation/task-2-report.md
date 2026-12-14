# Task 2 review report: `agentos.core`

## Reviewed commit

`5b5637340d930381d433bee54223c6a484ce8501` (`feat(core): settings, UUIDv7 ids, errors and clock (M2.1)`). The working tree was clean before the review. No implementation changes were needed, so no additional commit was created.

## Requirements review

- `errors.py` defines `AgentOSError` and `ConfigurationError` with the required inheritance.
- `clock.py` provides the `Clock` protocol, `SystemClock`, and aware UTC `utc_now()`.
- `ids.py` implements the UUIDv7 timestamp/version/variant layout and lock-protected 12-bit counter. It handles same-millisecond generation, clock rollback, and counter rollover while keeping generated IDs ordered.
- `settings.py` defines the requested fields and aliases, constrains the port fields, expands and absolutizes the home path, ignores empty environment values, and reads `.env` by default. URL assembly percent-encodes credentials; override schemes are normalized/restricted, TLS is required for remote hosts, and missing passwords raise `ConfigurationError`. Settings validation errors are translated to variable names without including invalid values.
- `tests/conftest.py` removes all `POSTGRES_*` and `AGENTOS_*` environment values under `monkeypatch`. The settings tests isolate `.env` reads where required.
- The implementation and supplied tests satisfy the behavior specified in the brief. No concrete defect was found.

## Checks

- Focused: `UV_CACHE_DIR=/tmp/agentos-uv-cache uv run pytest tests/unit/core -v` — 34 passed.
- Overall unit suite: `UV_CACHE_DIR=/tmp/agentos-uv-cache uv run pytest tests/unit -v` — 36 passed.
- Repository check: `UV_CACHE_DIR=/tmp/agentos-uv-cache scripts/check.sh` — exit 0; formatting, lint/type checks, and all 36 tests passed.

## Concerns

None found during this review. `database_url()` deliberately returns a credential-bearing URL as required by its interface; callers must preserve the method's “Never log it” instruction.

## Follow-up fix

The brief explicitly requires `populate_by_name=True`; the original model config omitted it. Added the setting in `backend/agentos/core/settings.py`. Enabling it caused Pydantic Settings to interpret the unrelated `HOME` environment variable as the `home` field, so `case_sensitive=True` was also added to preserve the specified `AGENTOS_HOME` alias behavior. The existing field-name constructor test and HOME isolation test both pass with this configuration.

- Focused core suite after fix: `UV_CACHE_DIR=/tmp/agentos-uv-cache uv run pytest tests/unit/core -q` — 34 passed.
- Repository check after fix: `UV_CACHE_DIR=/tmp/agentos-uv-cache scripts/check.sh` — exit 0; formatting, lint/type checks, and all 36 tests passed.
- Commit: pending at report update time.
