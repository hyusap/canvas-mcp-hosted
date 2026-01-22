"""Configuration management for Canvas MCP server.

Supports two modes:
1. Single-tenant (stdio): Credentials from environment variables
2. Multi-tenant (SSE): Credentials from bearer token per request

For SSE multi-tenant mode:
- Set CANVAS_MCP_TRANSPORT=sse
- Credentials come from bearer token in format: url|apikey
- CANVAS_API_TOKEN and CANVAS_API_URL are not required

For stdio single-tenant mode:
- CANVAS_API_TOKEN and CANVAS_API_URL are required
"""

import os
import sys
from typing import Literal

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

_INVALID_INT_ENV_VARS: dict[str, str] = {}

# Transport type
TransportType = Literal["stdio", "sse", "streamable-http"]


def _bool_env(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() == "true"


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    try:
        return int(value)
    except ValueError:
        _INVALID_INT_ENV_VARS[name] = value
        return default


class Config:
    """Configuration class for Canvas MCP server.
    
    Attributes:
        transport: Transport type ("stdio", "sse", or "streamable-http")
        multi_tenant: True if using SSE transport (credentials from bearer token)
        canvas_api_token: Canvas API token (only used in stdio mode)
        canvas_api_url: Canvas API URL (only used in stdio mode)
    """

    def __init__(self) -> None:
        # Transport configuration
        transport_env = os.getenv("CANVAS_MCP_TRANSPORT", "stdio").lower()
        if transport_env not in ("stdio", "sse", "streamable-http"):
            transport_env = "stdio"
        self.transport: TransportType = transport_env  # type: ignore
        
        # Multi-tenant mode is enabled for SSE/HTTP transports
        self.multi_tenant = self.transport in ("sse", "streamable-http")
        
        # Canvas API configuration (used in single-tenant stdio mode)
        # In multi-tenant mode, these come from the bearer token
        self.canvas_api_token = os.getenv("CANVAS_API_TOKEN", "")
        self.canvas_api_url = os.getenv("CANVAS_API_URL", "https://canvas.instructure.com/api/v1")

        # Optional configuration with defaults
        self.mcp_server_name = os.getenv("MCP_SERVER_NAME", "canvas-api")
        self.debug = _bool_env("DEBUG", False)
        self.api_timeout = _int_env("API_TIMEOUT", 30)
        self.cache_ttl = _int_env("CACHE_TTL", 300)
        self.max_concurrent_requests = _int_env("MAX_CONCURRENT_REQUESTS", 10)

        # Development configuration
        self.log_level = os.getenv("LOG_LEVEL", "INFO").upper()
        self.log_api_requests = _bool_env("LOG_API_REQUESTS", False)

        # Privacy and security configuration
        self.enable_data_anonymization = _bool_env("ENABLE_DATA_ANONYMIZATION", True)
        self.anonymization_debug = _bool_env("ANONYMIZATION_DEBUG", False)

        # Code execution sandbox configuration (best-effort by default)
        self.enable_ts_sandbox = _bool_env("ENABLE_TS_SANDBOX", False)
        self.ts_sandbox_mode = os.getenv("TS_SANDBOX_MODE", "auto").lower()
        self.ts_sandbox_block_outbound_network = _bool_env("TS_SANDBOX_BLOCK_OUTBOUND_NETWORK", False)
        self.ts_sandbox_allowlist_hosts = os.getenv("TS_SANDBOX_ALLOWLIST_HOSTS", "")
        self.ts_sandbox_cpu_limit = _int_env("TS_SANDBOX_CPU_LIMIT", 0)
        self.ts_sandbox_memory_limit_mb = _int_env("TS_SANDBOX_MEMORY_LIMIT_MB", 0)
        self.ts_sandbox_timeout_sec = _int_env("TS_SANDBOX_TIMEOUT_SEC", 0)
        self.ts_sandbox_container_image = os.getenv("TS_SANDBOX_CONTAINER_IMAGE", "node:20-alpine")

        # Optional metadata
        self.institution_name = os.getenv("INSTITUTION_NAME", "")
        self.timezone = os.getenv("TIMEZONE", "UTC")
        
        # SSE server configuration (for multi-tenant mode)
        self.sse_host = os.getenv("CANVAS_MCP_HOST", "0.0.0.0")
        self.sse_port = _int_env("CANVAS_MCP_PORT", 8000)
        self.sse_path = os.getenv("CANVAS_MCP_SSE_PATH", "/sse")

    @property
    def api_base_url(self) -> str:
        """Legacy compatibility for API_BASE_URL."""
        return self.canvas_api_url

    @property
    def api_token(self) -> str:
        """Legacy compatibility for API_TOKEN."""
        return self.canvas_api_token


# Global configuration instance
_config: Config | None = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = Config()
    return _config


def validate_config() -> bool:
    """Validate that required configuration is present.
    
    In multi-tenant mode (SSE), CANVAS_API_TOKEN and CANVAS_API_URL are not
    required as credentials come from the bearer token.
    
    Returns:
        True if configuration is valid, False otherwise.
    """
    config = get_config()
    unimplemented_env_vars = {
        "TOKEN_STORAGE_BACKEND": "token storage backend selection is not enforced yet",
        "TOKEN_ENVELOPE_KEY_SOURCE": "token envelope encryption is not enforced yet",
        "TOKEN_STARTUP_VALIDATION": "token startup validation is not enforced yet",
        "LOG_REDACT_PII": "PII redaction is not enforced yet",
        "LOG_ROTATION_DAYS": "log rotation is not enforced yet",
        "LOG_ACCESS_EVENTS": "access/audit logging is not implemented yet",
        "LOG_EXECUTION_EVENTS": "execution event logging is not implemented yet",
        "LOG_RETENTION_DAYS": "log retention is not enforced yet",
        "LOG_DESTINATION": "log destinations are not configurable yet",
        "SIEM_FORWARDING_ENABLED": "SIEM forwarding is not implemented yet",
        "FIREWALL_HINT": "firewall hints are documentation-only",
    }

    # In multi-tenant mode, Canvas credentials are not required from env vars
    if config.multi_tenant:
        print(f"Running in multi-tenant mode ({config.transport} transport)", file=sys.stderr)
        print(f"Credentials will be provided via bearer token (format: url|apikey)", file=sys.stderr)
    else:
        # Single-tenant mode requires Canvas credentials
        if not config.canvas_api_token:
            print("Error: CANVAS_API_TOKEN environment variable is required", file=sys.stderr)
            print("Please set it to your Canvas API token in your .env file", file=sys.stderr)
            print("Or use CANVAS_MCP_TRANSPORT=sse for multi-tenant mode", file=sys.stderr)
            return False

        if not config.canvas_api_url:
            print("Error: CANVAS_API_URL environment variable is required", file=sys.stderr)
            print("Please set it to your Canvas API URL in your .env file", file=sys.stderr)
            return False

        if not config.canvas_api_url.endswith("/api/v1"):
            print("Warning: CANVAS_API_URL should end with '/api/v1'", file=sys.stderr)
            print(f"Current URL: {config.canvas_api_url}", file=sys.stderr)

    if config.ts_sandbox_mode not in {"auto", "local", "container"}:
        print(
            "Warning: TS_SANDBOX_MODE should be one of auto, local, container; "
            f"defaulting to 'auto' (got '{config.ts_sandbox_mode}')",
            file=sys.stderr
        )

    for env_name, env_value in _INVALID_INT_ENV_VARS.items():
        print(
            f"Warning: {env_name} expects an integer; using default value "
            f"(got '{env_value}')",
            file=sys.stderr
        )

    for env_name, note in unimplemented_env_vars.items():
        if os.getenv(env_name):
            print(
                f"Warning: {env_name} is set but {note}.",
                file=sys.stderr
            )

    return True


# Legacy compatibility - these will be used by existing code
API_BASE_URL = get_config().api_base_url
API_TOKEN = get_config().api_token
