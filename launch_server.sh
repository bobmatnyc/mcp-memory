#!/bin/bash
# MCP Memory Server Launcher
# This script ensures the virtual environment is activated before starting the server

# Get the directory where this script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

# Activate the virtual environment
source "$SCRIPT_DIR/venv/bin/activate"

# Run the MCP server with the venv Python
exec python "$SCRIPT_DIR/src/mcp/server.py"