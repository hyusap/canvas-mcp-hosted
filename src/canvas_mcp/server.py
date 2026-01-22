#!/usr/bin/env python3
"""
Canvas MCP Server

A Model Context Protocol server for Canvas LMS integration.
Provides educators and students with AI-powered tools for course management,
assignment handling, discussion facilitation, student analytics, and personal
academic tracking.

Supports two transport modes:
1. stdio (single-tenant): Traditional MCP stdio transport with env var credentials
2. sse (multi-tenant): HTTP SSE transport with bearer token authentication
   - Bearer token format: url|apikey
   - Example: Authorization: Bearer https://canvas.instructure.com/api/v1|your_api_key
"""

import argparse
import sys

from fastmcp import FastMCP

from .core.config import get_config, validate_config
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


def create_server() -> FastMCP:
    """Create and configure the Canvas MCP server.
    
    In multi-tenant mode (SSE), sets up bearer token authentication using
    CanvasTokenVerifier. In single-tenant mode (stdio), no auth is required
    as credentials come from environment variables.
    
    Returns:
        Configured FastMCP server instance
    """
    config = get_config()
    
    # In multi-tenant mode, use bearer token authentication
    if config.multi_tenant:
        from .core.auth import CanvasTokenVerifier
        auth = CanvasTokenVerifier()
        mcp = FastMCP(config.mcp_server_name, auth=auth)
    else:
        # Single-tenant mode: no auth needed (credentials from env vars)
        mcp = FastMCP(config.mcp_server_name)
    
    return mcp


def register_all_tools(mcp: FastMCP) -> None:
    """Register all MCP tools, resources, and prompts."""
    log_info("Registering Canvas MCP tools...")

    # Register tools by category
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


def test_connection() -> bool:
    """Test the Canvas API connection."""
    log_info("Testing Canvas API connection...")

    try:
        import asyncio

        from .core.client import make_canvas_request

        async def test_api() -> bool:
            # Test with a simple API call
            response = await make_canvas_request("get", "/users/self")
            if "error" in response:
                log_error(f"API test failed: {response['error']}")
                return False
            else:
                user_name = response.get("name", "Unknown")
                log_info(f"✓ API connection successful! Connected as: {user_name}")
                return True

        return asyncio.run(test_api())

    except Exception as e:
        log_error("API test failed with exception", exc=e)
        return False


def main() -> None:
    """Main entry point for the Canvas MCP server."""
    parser = argparse.ArgumentParser(
        description="Canvas MCP Server - AI-powered Canvas LMS integration"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Test Canvas API connection and exit"
    )
    parser.add_argument(
        "--config",
        action="store_true",
        help="Show current configuration and exit"
    )

    args = parser.parse_args()

    # Validate configuration
    if not validate_config():
        print("\nPlease check your .env file configuration.", file=sys.stderr)
        print("Use the env.template file as a reference.", file=sys.stderr)
        sys.exit(1)

    config = get_config()

    # Handle special commands
    if args.config:
        print("Canvas MCP Server Configuration:", file=sys.stderr)
        print(f"  Server Name: {config.mcp_server_name}", file=sys.stderr)
        print(f"  Canvas API URL: {config.canvas_api_url}", file=sys.stderr)
        print(f"  Debug Mode: {config.debug}", file=sys.stderr)
        print(f"  API Timeout: {config.api_timeout}s", file=sys.stderr)
        print(f"  Cache TTL: {config.cache_ttl}s", file=sys.stderr)
        sandbox_mode = config.ts_sandbox_mode
        if sandbox_mode not in {"auto", "local", "container"}:
            sandbox_mode = "auto"
        print(f"  Sandbox Enabled: {config.enable_ts_sandbox}", file=sys.stderr)
        if config.enable_ts_sandbox:
            print(f"  Sandbox Mode: {sandbox_mode}", file=sys.stderr)
            if config.ts_sandbox_timeout_sec > 0:
                print(
                    f"  Sandbox Timeout: {config.ts_sandbox_timeout_sec}s",
                    file=sys.stderr
                )
            if config.ts_sandbox_memory_limit_mb > 0:
                print(
                    f"  Sandbox Memory: {config.ts_sandbox_memory_limit_mb}MB",
                    file=sys.stderr
                )
            if config.ts_sandbox_cpu_limit > 0:
                print(
                    f"  Sandbox CPU Limit: {config.ts_sandbox_cpu_limit}s",
                    file=sys.stderr
                )
            if config.ts_sandbox_block_outbound_network:
                allowlist = config.ts_sandbox_allowlist_hosts or "canvas API only"
                print(
                    f"  Sandbox Network Allowlist: {allowlist}",
                    file=sys.stderr
                )
        if config.institution_name:
            print(f"  Institution: {config.institution_name}", file=sys.stderr)
        sys.exit(0)

    if args.test:
        if test_connection():
            print("✓ All tests passed!", file=sys.stderr)
            sys.exit(0)
        else:
            print("✗ Connection test failed!", file=sys.stderr)
            sys.exit(1)

    # Normal server startup
    if config.multi_tenant:
        log_info(f"Starting Canvas MCP server in multi-tenant mode ({config.transport})")
        log_info(f"Server URL: http://{config.sse_host}:{config.sse_port}{config.sse_path}")
        log_info("Authentication: Bearer token (format: url|apikey)")
    else:
        log_info(f"Starting Canvas MCP server with API URL: {config.canvas_api_url}")
    
    if config.institution_name:
        log_info(f"Institution: {config.institution_name}")
    log_info("Use Ctrl+C to stop the server")

    # Create and configure server
    mcp = create_server()
    register_all_tools(mcp)

    try:
        # Run the server with appropriate transport
        if config.multi_tenant:
            mcp.run(
                transport=config.transport,
                host=config.sse_host,
                port=config.sse_port,
                path=config.sse_path,
            )
        else:
            mcp.run(transport=config.transport)
    except KeyboardInterrupt:
        log_info("\nShutting down server...")
    except Exception as e:
        log_error("Server error", exc=e)
        sys.exit(1)
    finally:
        # Cleanup HTTP client resources (only needed for single-tenant mode)
        if not config.multi_tenant:
            import asyncio
            from .core.client import cleanup_http_client
            asyncio.run(cleanup_http_client())
        log_info("Server stopped")


if __name__ == "__main__":
    main()
