#!/usr/bin/env python3
"""
Canvas MCP SSE Server

A multi-tenant Model Context Protocol server for Canvas LMS integration
using HTTP/SSE transport. Supports multiple tenants via bearer token authentication
in the format: url|apikey
"""

import argparse
import sys
from typing import Any

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
import uvicorn

from .core.client import set_request_credentials, clear_request_credentials
from .core.logging import log_error, log_info
from .resources import register_resources_and_prompts
from .tools import (
    register_accessibility_tools,
    register_assignment_tools,
    register_code_execution_tools,
    register_course_tools,
    register_discovery_tools,
    register_discussion_tools,
    register_file_tools,
    register_messaging_tools,
    register_module_tools,
    register_other_tools,
    register_page_tools,
    register_peer_review_comment_tools,
    register_peer_review_tools,
    register_rubric_tools,
    register_student_tools,
)


def parse_bearer_token(token: str) -> tuple[str, str] | None:
    """
    Parse a bearer token in the format: url|apikey

    Args:
        token: Bearer token string in format "url|apikey"

    Returns:
        Tuple of (api_url, api_token) if valid, None otherwise
    """
    try:
        parts = token.split("|", 1)
        if len(parts) != 2:
            log_error(f"Invalid token format: expected 'url|apikey', got {len(parts)} parts")
            return None

        api_url, api_token = parts

        # Validate URL
        if not api_url.startswith("http"):
            log_error("Invalid API URL: must start with http/https")
            return None

        # Ensure URL ends with /api/v1
        if not api_url.endswith("/api/v1"):
            if api_url.endswith("/"):
                api_url = api_url.rstrip("/") + "/api/v1"
            else:
                api_url = api_url + "/api/v1"

        # Validate token is not empty
        if not api_token or not api_token.strip():
            log_error("API token is empty")
            return None

        return (api_url, api_token.strip())

    except Exception as e:
        log_error(f"Error parsing bearer token: {e}")
        return None


class AuthMiddleware:
    """ASGI middleware to handle bearer token authentication and extract tenant credentials."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Extract authorization header
        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode("utf-8")

        # Check if authorization is present
        if not auth_header:
            response = JSONResponse(
                status_code=401,
                content={
                    "error": "Missing Authorization header",
                    "message": "Please provide a bearer token in format: url|apikey"
                }
            )
            await response(scope, receive, send)
            return

        # Parse bearer token
        if not auth_header.startswith("Bearer "):
            response = JSONResponse(
                status_code=401,
                content={
                    "error": "Invalid Authorization header",
                    "message": "Authorization header must be in format: Bearer <token>"
                }
            )
            await response(scope, receive, send)
            return

        token = auth_header[7:]  # Remove "Bearer " prefix
        credentials = parse_bearer_token(token)

        if credentials is None:
            response = JSONResponse(
                status_code=401,
                content={
                    "error": "Invalid bearer token",
                    "message": "Token must be in format: url|apikey (e.g., https://canvas.instructure.com/api/v1|your-api-key)"
                }
            )
            await response(scope, receive, send)
            return

        # Set credentials in the request context for the Canvas client to use
        api_url, api_token = credentials
        set_request_credentials(api_url, api_token)

        # Log the request (without exposing the full token)
        log_info(f"Request from tenant: {api_url}")

        try:
            await self.app(scope, receive, send)
        finally:
            # Clean up credentials after request
            clear_request_credentials()


def create_mcp_server():  # type: ignore
    """Create and configure the Canvas MCP server with all tools."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("canvas-api-sse")

    # Register all tools
    log_info("Registering Canvas MCP tools...")
    register_course_tools(mcp)
    register_assignment_tools(mcp)
    register_discussion_tools(mcp)
    register_file_tools(mcp)
    register_module_tools(mcp)
    register_other_tools(mcp)
    register_page_tools(mcp)
    register_rubric_tools(mcp)
    register_peer_review_tools(mcp)
    register_peer_review_comment_tools(mcp)
    register_messaging_tools(mcp)
    register_student_tools(mcp)
    register_accessibility_tools(mcp)
    register_discovery_tools(mcp)
    register_code_execution_tools(mcp)

    # Register resources and prompts
    register_resources_and_prompts(mcp)

    log_info("All Canvas MCP tools registered successfully!")

    return mcp


def create_app() -> Starlette:
    """Create the Starlette ASGI application with MCP server and authentication."""

    # Create MCP server
    mcp = create_mcp_server()

    # Get the SSE app from FastMCP (this already has routes and middleware configured)
    sse_base_app = mcp.sse_app()

    # We need to inject our auth middleware into the existing app
    # Add our auth middleware to the beginning of the middleware stack
    existing_middleware = list(sse_base_app.user_middleware)
    new_middleware = [Middleware(AuthMiddleware)] + existing_middleware

    # Create a new app with our auth middleware
    app = Starlette(
        routes=sse_base_app.routes,
        middleware=new_middleware
    )

    return app


def main() -> None:
    """Main entry point for the Canvas MCP SSE server."""
    parser = argparse.ArgumentParser(
        description="Canvas MCP SSE Server - Multi-tenant Canvas LMS integration"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind to (default: 127.0.0.1)"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind to (default: 8000)"
    )

    args = parser.parse_args()

    log_info(f"Starting Canvas MCP SSE server on {args.host}:{args.port}")
    log_info("Authentication: Bearer token in format 'url|apikey'")
    log_info("Example: Authorization: Bearer https://canvas.instructure.com/api/v1|your-api-key")
    log_info("Use Ctrl+C to stop the server")

    try:
        # Create and run the app
        app = create_app()
        uvicorn.run(
            app,
            host=args.host,
            port=args.port,
            log_level="info"
        )
    except KeyboardInterrupt:
        log_info("\nShutting down server...")
    except Exception as e:
        log_error("Server error", exc=e)
        sys.exit(1)
    finally:
        # Cleanup
        import asyncio
        from .core.client import cleanup_http_client
        asyncio.run(cleanup_http_client())
        log_info("Server stopped")


if __name__ == "__main__":
    main()
