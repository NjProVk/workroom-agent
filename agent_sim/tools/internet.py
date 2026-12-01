"""Compatibility exports for the canonical MCP network implementations.

Runtime network tools are registered by mcp_tools/network/server.py. Legacy Python
imports use those same functions through LangChain wrappers; fixes and proxy support
therefore live in one implementation. This module does not start an MCP server.
"""
from langchain_core.tools import StructuredTool

from agent_sim.mcp_tools.network import server as _network

http_request = StructuredTool.from_function(_network.http_request)
dns_lookup = StructuredTool.from_function(_network.dns_lookup)
check_internet = StructuredTool.from_function(_network.check_internet)

# Kept for callers that used the old parsing helpers.
_format_size = _network._format_size
_get_status_description = _network._get_status_description
_validate_url = _network._validate_url
_extract_from_html = _network._extract_from_html

__all__ = ["http_request", "dns_lookup", "check_internet"]
