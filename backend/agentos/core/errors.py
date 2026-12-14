"""Base exception types for AgentOS."""


class AgentOSError(Exception):
    """Base class for every error AgentOS raises on purpose."""


class ConfigurationError(AgentOSError):
    """The configuration is missing or invalid. Messages never contain secret values."""
