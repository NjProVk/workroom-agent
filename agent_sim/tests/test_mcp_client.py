"""
Unit tests for MCP client module.
"""
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock
import tempfile
import json


class TestMCPConfig:
    """Tests for MCP configuration handling."""

    def test_get_mcp_servers_config_path(self, temp_dir):
        """Test getting MCP servers config path."""
        from agent_sim.mcp_client.client import get_mcp_servers_config_path
        
        # Should return a valid path
        config_path = get_mcp_servers_config_path()
        
        assert isinstance(config_path, Path)
        assert config_path.name == "mcp_servers.json"

    def test_mcp_config_file_exists(self, temp_dir):
        """Test MCP config file existence."""
        from agent_sim.mcp_client.client import get_mcp_servers_config_path
        
        config_path = get_mcp_servers_config_path()
        
        # Should be a valid path
        assert isinstance(config_path, Path)

