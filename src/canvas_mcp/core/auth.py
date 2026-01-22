"""Multi-tenant authentication for Canvas MCP SSE server.

This module provides bearer token authentication where tokens are in the format:
    url|apikey

For example:
    https://canvas.instructure.com/api/v1|1234567890abcdef

The Canvas URL and API key are extracted from the bearer token and stored
in the access token claims for use by the Canvas API client.
"""

from typing import Any

from fastmcp.server.auth import AccessToken, TokenVerifier

from .logging import log_error, log_info


class CanvasTokenVerifier(TokenVerifier):
    """Token verifier for Canvas MCP multi-tenant authentication.
    
    Validates bearer tokens in the format `url|apikey` and stores the
    Canvas credentials in the access token claims for per-request use.
    
    Usage:
        auth = CanvasTokenVerifier()
        mcp = FastMCP("canvas-mcp", auth=auth)
        mcp.run(transport="sse")
    
    The bearer token format is:
        Authorization: Bearer https://canvas.example.com/api/v1|your_api_key
    
    In tools, access the credentials via:
        from fastmcp.server.dependencies import get_access_token
        token = get_access_token()
        canvas_url = token.claims["canvas_url"]
        canvas_api_key = token.claims["canvas_api_key"]
    """

    def __init__(self) -> None:
        """Initialize the Canvas token verifier."""
        super().__init__(required_scopes=None)
    
    async def verify_token(self, token: str) -> AccessToken | None:
        """Verify and parse a Canvas bearer token.
        
        Args:
            token: Bearer token in format "url|apikey"
        
        Returns:
            AccessToken with canvas_url and canvas_api_key in claims if valid,
            None if the token format is invalid.
        """
        if not token or "|" not in token:
            log_error(
                "Invalid token format. Expected 'url|apikey' format. "
                "Example: 'https://canvas.instructure.com/api/v1|your_api_token'"
            )
            return None
        
        # Split on first | only (in case API key contains |)
        parts = token.split("|", 1)
        if len(parts) != 2:
            log_error("Invalid token format: missing separator")
            return None
        
        canvas_url, canvas_api_key = parts
        
        # Basic validation
        if not canvas_url:
            log_error("Invalid token: Canvas URL is empty")
            return None
        
        if not canvas_api_key:
            log_error("Invalid token: Canvas API key is empty")
            return None
        
        # Validate URL format
        if not canvas_url.startswith(("http://", "https://")):
            log_error(f"Invalid token: Canvas URL must start with http:// or https://")
            return None
        
        # Normalize URL - ensure it ends with /api/v1
        canvas_url = canvas_url.rstrip("/")
        if not canvas_url.endswith("/api/v1"):
            # Try to append /api/v1 if it's a base URL
            if "/api/" not in canvas_url:
                canvas_url = f"{canvas_url}/api/v1"
        
        # Generate a client ID from the URL (for logging/tracking)
        # Extract domain from URL for client_id
        try:
            from urllib.parse import urlparse
            parsed = urlparse(canvas_url)
            client_id = parsed.netloc or "unknown"
        except Exception:
            client_id = "canvas-client"
        
        log_info(f"Authenticated Canvas client: {client_id}")
        
        # Create claims with Canvas credentials
        claims: dict[str, Any] = {
            "canvas_url": canvas_url,
            "canvas_api_key": canvas_api_key,
            "client_id": client_id,
        }
        
        return AccessToken(
            token=token,
            client_id=client_id,
            scopes=["canvas:read", "canvas:write"],
            expires_at=None,  # Tokens don't expire on our side
            claims=claims,
        )


def get_canvas_credentials() -> tuple[str, str] | None:
    """Get Canvas credentials from the current request context.
    
    This should be called from within a tool handler to get the
    Canvas URL and API key for the current tenant.
    
    Returns:
        Tuple of (canvas_url, canvas_api_key) if authenticated,
        None if no valid authentication is present.
    
    Raises:
        RuntimeError: If called outside of a request context.
    """
    from fastmcp.server.dependencies import get_access_token
    
    access_token = get_access_token()
    if access_token is None:
        return None
    
    claims = access_token.claims
    canvas_url = claims.get("canvas_url")
    canvas_api_key = claims.get("canvas_api_key")
    
    if not canvas_url or not canvas_api_key:
        return None
    
    return (canvas_url, canvas_api_key)
