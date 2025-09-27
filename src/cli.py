#!/usr/bin/env python3
"""
CLI entry point for Memory Service MCP Server
"""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.mcp.server import MCPServer


def setup_logging(verbose: bool = False):
    """Configure logging based on verbosity"""
    level = logging.DEBUG if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s' if verbose else '%(message)s'
    )


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description='Memory Service MCP Server - A 3-tier memory system for AI assistants',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Environment Variables:
  TURSO_URL         Database URL (required)
  TURSO_AUTH_TOKEN  Authentication token (required)
  MCP_DEBUG         Enable debug output (0 or 1, default: 0)

Examples:
  # Start MCP server (reads from stdin, writes to stdout)
  mcp-memory-server

  # Start with verbose logging
  mcp-memory-server --verbose

  # Start with custom database
  mcp-memory-server --database-url libsql://... --auth-token ...

  # Enable debug mode
  MCP_DEBUG=1 mcp-memory-server

Integration with Claude Desktop:
  Add to your Claude Desktop config:
  {
    "mcpServers": {
      "memory": {
        "command": "mcp-memory-server"
      }
    }
  }
        """
    )

    parser.add_argument(
        '--database-url',
        help='Database URL (overrides TURSO_URL env var)',
        default=os.getenv('TURSO_URL')
    )

    parser.add_argument(
        '--auth-token',
        help='Authentication token (overrides TURSO_AUTH_TOKEN env var)',
        default=os.getenv('TURSO_AUTH_TOKEN')
    )

    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Enable verbose logging to stderr'
    )

    parser.add_argument(
        '--version',
        action='version',
        version='Memory Service MCP Server v1.0.0'
    )

    args = parser.parse_args()

    # Set up logging
    setup_logging(args.verbose or os.getenv('MCP_DEBUG') == '1')

    # Validate required parameters
    if not args.database_url or not args.auth_token:
        parser.error(
            "Database URL and auth token are required.\n"
            "Set TURSO_URL and TURSO_AUTH_TOKEN environment variables or use --database-url and --auth-token"
        )

    # Create and run server
    try:
        server = MCPServer(args.database_url, args.auth_token)
        asyncio.run(server.handle_stdio())
    except KeyboardInterrupt:
        print("\nShutting down...", file=sys.stderr)
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()