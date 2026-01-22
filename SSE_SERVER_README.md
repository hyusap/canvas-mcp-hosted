# Canvas MCP SSE Server

A multi-tenant Server-Sent Events (SSE) implementation of the Canvas MCP server. This allows multiple Canvas instances to be served from a single server without requiring environment variables.

## Features

- **Multi-tenant Support**: Serve multiple Canvas instances from a single server
- **No Environment Variables**: Authentication credentials are passed via bearer tokens
- **SSE Transport**: Uses Server-Sent Events for real-time communication
- **Per-Request Credentials**: Each request can use different Canvas instance credentials

## Installation

```bash
pip install -e .
```

## Usage

### Starting the Server

```bash
# Start on default port 8000
canvas-mcp-sse-server

# Start on custom port
canvas-mcp-sse-server --port 8080

# Start on custom host and port
canvas-mcp-sse-server --host 0.0.0.0 --port 8080
```

### Authentication Format

The bearer token must be in the format: `url|apikey`

Example:
```
Authorization: Bearer https://canvas.instructure.com/api/v1|1072~yourApiKeyHere
```

### Using with MCP Clients

#### Python Client Example

```python
import asyncio
from mcp.client.session import ClientSession
from mcp.client.sse import sse_client

async def connect_to_canvas():
    # Format: url|apikey
    canvas_url = "https://canvas.instructure.com/api/v1"
    api_key = "your-api-key-here"
    bearer_token = f"{canvas_url}|{api_key}"

    # Connect to SSE server
    async with sse_client(
        url="http://localhost:8000/sse",
        headers={"Authorization": f"Bearer {bearer_token}"}
    ) as (read, write):
        async with ClientSession(read, write) as session:
            # Initialize session
            await session.initialize()

            # List available tools
            tools = await session.list_tools()
            print(f"Available tools: {len(tools.tools)}")

            # Call a tool
            result = await session.call_tool("list_courses", {})
            print(result)

asyncio.run(connect_to_canvas())
```

#### Claude Desktop Configuration

Add to your Claude Desktop MCP settings:

```json
{
  "mcpServers": {
    "canvas-berkeley": {
      "url": "http://localhost:8000/sse",
      "transport": {
        "type": "sse",
        "headers": {
          "Authorization": "Bearer https://bcourses.berkeley.edu/api/v1|YOUR_API_KEY"
        }
      }
    },
    "canvas-illinois": {
      "url": "http://localhost:8000/sse",
      "transport": {
        "type": "sse",
        "headers": {
          "Authorization": "Bearer https://canvas.illinois.edu/api/v1|YOUR_API_KEY"
        }
      }
    }
  }
}
```

## API Endpoints

- `GET /sse` - SSE endpoint for real-time communication
- `POST /messages/` - Message endpoint for sending requests

## Security Considerations

1. **HTTPS in Production**: Always use HTTPS in production to protect API keys
2. **API Key Rotation**: Regularly rotate Canvas API keys
3. **Network Security**: Use firewalls to restrict access to the server
4. **Localhost Binding**: For local development, bind to 127.0.0.1 (default)
5. **Monitoring**: Monitor failed authentication attempts

## Differences from stdio Server

| Feature | stdio Server | SSE Server |
|---------|-------------|------------|
| Transport | Standard I/O | HTTP/SSE |
| Authentication | Environment variables | Bearer tokens |
| Multi-tenant | No | Yes |
| Remote Access | No | Yes |
| Deployment | Local only | Can be hosted |

## Testing

Run the included test client:

```bash
python test_sse_client.py https://canvas.instructure.com/api/v1 your-api-key
```

## Troubleshooting

### 401 Unauthorized

- Check that the bearer token format is correct: `url|apikey`
- Ensure the URL ends with `/api/v1`
- Verify the API key is valid

### Connection Refused

- Check that the server is running
- Verify the host and port are correct
- Check firewall settings

### No Courses Found

- Verify the API key has the correct permissions
- Check that the user has access to courses
- Ensure the Canvas URL is correct

## Architecture

The SSE server uses:
- **FastMCP**: Model Context Protocol server framework
- **Starlette**: ASGI framework for HTTP handling
- **Uvicorn**: ASGI server
- **Context Variables**: For per-request credential isolation

## Development

To run in development mode:

```bash
python -m canvas_mcp.sse_server --port 8000
```

Server logs will show:
- Authentication attempts
- Tenant information (Canvas URL)
- Request handling

## License

MIT License - See LICENSE file for details
