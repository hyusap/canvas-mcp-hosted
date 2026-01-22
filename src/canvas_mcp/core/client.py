"""HTTP client and Canvas API utilities."""

import asyncio
import sys
from contextvars import ContextVar
from typing import Any
from urllib.parse import urlencode

import httpx

from .anonymization import anonymize_response_data

# Rate limit retry configuration
MAX_RETRIES = 3
INITIAL_BACKOFF_SECONDS = 2

# HTTP client will be initialized with configuration
http_client: httpx.AsyncClient | None = None

# Context variable for per-request credentials (SSE mode)
_request_credentials: ContextVar[tuple[str, str] | None] = ContextVar('request_credentials', default=None)


def _determine_data_type(endpoint: str) -> str:
    """Determine the type of data based on the API endpoint."""
    endpoint_lower = endpoint.lower()

    if '/users' in endpoint_lower:
        return 'users'
    elif '/discussion_topics' in endpoint_lower and '/entries' in endpoint_lower:
        return 'discussions'
    elif '/discussion' in endpoint_lower:
        return 'discussions'
    elif '/submissions' in endpoint_lower:
        return 'submissions'
    elif '/assignments' in endpoint_lower:
        return 'assignments'
    elif '/enrollments' in endpoint_lower:
        return 'users'  # Enrollments contain user data
    else:
        return 'general'


def _should_anonymize_endpoint(endpoint: str) -> bool:
    """Determine if an endpoint should have its data anonymized."""
    # Don't anonymize these endpoints as they don't contain student data
    safe_endpoints = [
        '/courses',  # Course info without student data (unless it includes users)
        '/self',     # User's own profile
        '/accounts', # Account information
        '/terms',    # Academic terms
    ]

    endpoint_lower = endpoint.lower()

    # Always anonymize discussion entries as they contain student posts
    if '/discussion_topics' in endpoint_lower and '/entries' in endpoint_lower:
        return True

    # Check if it's a safe endpoint
    for safe in safe_endpoints:
        if safe in endpoint_lower and '/users' not in endpoint_lower:
            return False

    # Anonymize endpoints that contain student data
    student_data_endpoints = [
        '/users',
        '/discussion',
        '/submissions',
        '/enrollments',
        '/groups',
        '/analytics'
    ]

    return any(student_endpoint in endpoint_lower for student_endpoint in student_data_endpoints)


def set_request_credentials(api_url: str, api_token: str) -> None:
    """Set credentials for the current request context (SSE mode)."""
    _request_credentials.set((api_url, api_token))


def clear_request_credentials() -> None:
    """Clear credentials from the current request context."""
    _request_credentials.set(None)


def _get_http_client() -> httpx.AsyncClient:
    """Get or create the HTTP client with current configuration."""
    from .. import __version__

    # Check if we have per-request credentials (SSE mode)
    credentials = _request_credentials.get()
    if credentials is not None:
        api_url, api_token = credentials
        # Create a new client for this request with tenant-specific credentials
        return httpx.AsyncClient(
            headers={
                'Authorization': f'Bearer {api_token}',
                'User-Agent': f'canvas-mcp/{__version__} (https://github.com/vishalsachdev/canvas-mcp)'
            },
            timeout=30  # Default timeout for per-request clients
        )

    # Fall back to global client (stdio mode)
    global http_client
    if http_client is None:
        from .config import get_config
        config = get_config()
        http_client = httpx.AsyncClient(
            headers={
                'Authorization': f'Bearer {config.api_token}',
                'User-Agent': f'canvas-mcp/{__version__} (https://github.com/vishalsachdev/canvas-mcp)'
            },
            timeout=config.api_timeout
        )
    return http_client


async def cleanup_http_client() -> None:
    """Close the HTTP client and release resources."""
    global http_client
    if http_client is not None:
        await http_client.aclose()
        http_client = None


async def make_canvas_request(
    method: str,
    endpoint: str,
    params: dict[str, Any] | None = None,
    data: dict[str, Any] | None = None,
    use_form_data: bool = False,
    skip_anonymization: bool = False
) -> Any:
    """Make a request to the Canvas API with proper error handling.

    Automatically retries on rate limit errors (429) with exponential backoff.

    Args:
        method: HTTP method (get, post, put, delete)
        endpoint: Canvas API endpoint
        params: Query parameters
        data: Request body data
        use_form_data: Use form data instead of JSON
        skip_anonymization: Skip anonymization (used by paginated fetchers)
    """

    # Check if we have per-request credentials (SSE mode)
    credentials = _request_credentials.get()
    if credentials is not None:
        api_base_url, _ = credentials
        client = _get_http_client()
        # Per-request client needs to be closed after use
        should_close_client = True
    else:
        # Use global config (stdio mode)
        from .config import get_config
        config = get_config()
        api_base_url = config.api_base_url
        client = _get_http_client()
        should_close_client = False

    # Ensure the endpoint starts with a slash
    if not endpoint.startswith('/'):
        endpoint = f"/{endpoint}"

    # Construct the full URL
    url = f"{api_base_url.rstrip('/')}{endpoint}"

    # Get config for logging (only if available)
    try:
        from .config import get_config
        config = get_config()
        log_api_requests = config.log_api_requests
        enable_data_anonymization = config.enable_data_anonymization
        anonymization_debug = config.anonymization_debug
    except Exception:
        # In SSE mode without config, use defaults
        log_api_requests = False
        enable_data_anonymization = True
        anonymization_debug = False

    # Retry loop for rate limiting
    for attempt in range(MAX_RETRIES + 1):
        try:
            # Log the request for debugging (if enabled)
            if log_api_requests:
                retry_info = f" (retry {attempt}/{MAX_RETRIES})" if attempt > 0 else ""
                print(f"Making {method.upper()} request to {url}{retry_info}", file=sys.stderr)

            if method.lower() == "get":
                response = await client.get(url, params=params)
            elif method.lower() == "post":
                if use_form_data:
                    # Handle list of tuples separately to work around httpx async bug
                    # with duplicate keys (e.g., module[prerequisite_module_ids][])
                    if isinstance(data, list):
                        encoded = urlencode(data)
                        response = await client.post(
                            url,
                            content=encoded,
                            headers={"Content-Type": "application/x-www-form-urlencoded"}
                        )
                    else:
                        response = await client.post(url, data=data)
                else:
                    response = await client.post(url, json=data)
            elif method.lower() == "put":
                if use_form_data:
                    # Handle list of tuples separately to work around httpx async bug
                    if isinstance(data, list):
                        encoded = urlencode(data)
                        response = await client.put(
                            url,
                            content=encoded,
                            headers={"Content-Type": "application/x-www-form-urlencoded"}
                        )
                    else:
                        response = await client.put(url, data=data)
                else:
                    response = await client.put(url, json=data)
            elif method.lower() == "delete":
                response = await client.delete(url, params=params)
            else:
                return {"error": f"Unsupported method: {method}"}

            response.raise_for_status()
            result = response.json()

            # Apply anonymization if enabled and this endpoint contains student data
            # Skip if explicitly requested (e.g., from paginated fetcher that will anonymize the full result)
            if not skip_anonymization and enable_data_anonymization and _should_anonymize_endpoint(endpoint):
                data_type = _determine_data_type(endpoint)
                result = anonymize_response_data(result, data_type)

                # Log anonymization for debugging (if enabled)
                if anonymization_debug:
                    print(f"🔒 Applied {data_type} anonymization to {endpoint}", file=sys.stderr)

            # Close per-request client if needed
            if should_close_client:
                await client.aclose()

            return result

        except httpx.HTTPStatusError as e:
            # Handle rate limiting with exponential backoff
            if e.response.status_code == 429 and attempt < MAX_RETRIES:
                # Check for Retry-After header
                retry_after = e.response.headers.get('Retry-After')
                if retry_after:
                    try:
                        wait_time = int(retry_after)
                    except ValueError:
                        wait_time = INITIAL_BACKOFF_SECONDS * (2 ** attempt)
                else:
                    wait_time = INITIAL_BACKOFF_SECONDS * (2 ** attempt)

                print(f"⏳ Rate limited (429). Retrying in {wait_time}s... (attempt {attempt + 1}/{MAX_RETRIES})", file=sys.stderr)
                await asyncio.sleep(wait_time)
                continue

            # Not a rate limit error or out of retries - format and return error
            error_message = f"HTTP error: {e.response.status_code}"
            try:
                error_details = e.response.json()
                error_message += f", Details: {error_details}"
            except ValueError:
                error_details = e.response.text
                error_message += f", Text: {error_details}"

            print(f"API error: {error_message}", file=sys.stderr)
            return {"error": error_message}

        except Exception as e:
            print(f"Request failed: {str(e)}", file=sys.stderr)
            # Close per-request client if needed
            if should_close_client:
                await client.aclose()
            return {"error": f"Request failed: {str(e)}"}

    # Should never reach here, but just in case
    # Close per-request client if needed
    if should_close_client:
        await client.aclose()
    return {"error": "Max retries exceeded"}


async def upload_file_to_storage(
    upload_url: str,
    upload_params: dict[str, Any],
    file_path: str,
    filename: str,
    content_type: str
) -> dict[str, Any]:
    """Upload a file to Canvas storage URL (step 2 of 3-step upload process).

    This function handles the multipart file upload to S3/Instructure storage.
    It's called after requesting an upload URL from the Canvas API.

    Args:
        upload_url: The pre-signed upload URL from Canvas API
        upload_params: Additional parameters required by the storage (from Canvas API)
        file_path: Local filesystem path to the file
        filename: Name to use for the uploaded file
        content_type: MIME type of the file

    Returns:
        Response from the storage service, typically containing file confirmation
        or redirect location

    Note:
        This posts to external storage (S3/Instructure), not the Canvas API.
        The response handling differs from regular Canvas API calls.
    """
    from .config import get_config

    config = get_config()

    # Create a separate client for external uploads (no auth header needed)
    async with httpx.AsyncClient(timeout=config.api_timeout) as client:
        try:
            # Read the file content
            with open(file_path, 'rb') as f:
                file_content = f.read()

            # Build multipart form data
            # upload_params contains required fields like 'key', 'Policy', 'Signature', etc.
            files = {
                'file': (filename, file_content, content_type)
            }

            # Log for debugging
            if config.log_api_requests:
                print(f"Uploading file to storage: {upload_url}", file=sys.stderr)
                print(f"  Filename: {filename}", file=sys.stderr)
                print(f"  Content-Type: {content_type}", file=sys.stderr)
                print(f"  Size: {len(file_content)} bytes", file=sys.stderr)

            # Make the upload request
            # Note: follow_redirects=False because Canvas may return a 3xx with file info
            response = await client.post(
                upload_url,
                data=upload_params,
                files=files,
                follow_redirects=False
            )

            # Canvas storage upload can return:
            # - 200/201 with JSON body containing file info
            # - 301/302/303 redirect to Canvas API with file info
            if response.status_code in (200, 201):
                # Direct success response
                try:
                    return response.json()
                except ValueError:
                    # Some storage backends return empty success
                    return {"success": True, "status_code": response.status_code}

            elif response.status_code in (301, 302, 303):
                # Redirect - follow it to get file info from Canvas
                redirect_url = response.headers.get('Location')
                if redirect_url:
                    # Follow the redirect to get file info
                    # This goes back to Canvas API, needs auth
                    canvas_client = _get_http_client()
                    confirm_response = await canvas_client.get(redirect_url)
                    confirm_response.raise_for_status()
                    return confirm_response.json()
                else:
                    return {"error": "Redirect without Location header"}

            else:
                # Unexpected status
                error_text = response.text
                return {
                    "error": f"Storage upload failed with status {response.status_code}",
                    "details": error_text
                }

        except FileNotFoundError:
            return {"error": f"File not found: {file_path}"}
        except PermissionError:
            return {"error": f"Permission denied reading file: {file_path}"}
        except httpx.TimeoutException:
            return {"error": "Upload timed out"}
        except Exception as e:
            return {"error": f"Upload failed: {str(e)}"}


async def fetch_all_paginated_results(endpoint: str, params: dict[str, Any] | None = None) -> Any:
    """Fetch all results from a paginated Canvas API endpoint.

    Handles pagination automatically and applies anonymization once to the complete dataset
    to ensure consistent anonymization across all pages.
    """
    if params is None:
        params = {}

    # Ensure we get a reasonable number per page
    if "per_page" not in params:
        params["per_page"] = 100

    all_results: list[Any] = []
    page = 1

    while True:
        current_params = {**params, "page": page}
        # Skip anonymization on individual pages - we'll anonymize the complete dataset
        response = await make_canvas_request("get", endpoint, params=current_params, skip_anonymization=True)

        if isinstance(response, dict) and "error" in response:
            print(f"Error fetching page {page}: {response['error']}", file=sys.stderr)
            return response

        if not response or not isinstance(response, list) or len(response) == 0:
            break

        all_results.extend(response)

        # If we got fewer results than requested per page, we're done
        if len(response) < params.get("per_page", 100):
            break

        page += 1

    # Apply anonymization to the complete result set if needed
    try:
        from .config import get_config
        config = get_config()
        enable_data_anonymization = config.enable_data_anonymization
        anonymization_debug = config.anonymization_debug
    except Exception:
        # In SSE mode without config, use defaults
        enable_data_anonymization = True
        anonymization_debug = False

    if enable_data_anonymization and _should_anonymize_endpoint(endpoint):
        data_type = _determine_data_type(endpoint)
        all_results = anonymize_response_data(all_results, data_type)

        if anonymization_debug:
            print(f"🔒 Applied {data_type} anonymization to paginated results from {endpoint}", file=sys.stderr)

    return all_results
