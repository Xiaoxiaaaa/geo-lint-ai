"""Runtime errors. Every subclass of GeoLintError maps to exit code 2."""


class GeoLintError(Exception):
    """A runtime problem that is not a lint finding (bad input, config, network)."""


class ConfigError(GeoLintError):
    pass


class InputError(GeoLintError):
    """Missing file, empty glob, unreadable stdin."""


class FetchError(GeoLintError):
    """Network-level failure: DNS, timeout, TLS, too many redirects."""


class EncodingUnavailable(GeoLintError):
    """The tiktoken encoding is neither bundled, cached, nor downloadable."""


class DependencyMissing(GeoLintError):
    """An optional extra (e.g. playwright for --render) is not installed."""
