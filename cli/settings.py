"""Configuration management for PIPES CLI."""

import json
import os
from pathlib import Path
from typing import Optional


class Settings:
    """Manage CLI configuration and credentials."""

    def __init__(self):
        self.config_dir = Path.home() / ".nlr-pipes"
        self.config_file = self.config_dir / "config.json"
        self.config_dir.mkdir(exist_ok=True)

    def save_token(self, token: str, base_url: str = "https://127.0.0.1:8000"):
        """Save authentication token to config file."""
        config_data = {"token": token, "base_url": base_url}
        with open(self.config_file, "w") as f:
            json.dump(config_data, f, indent=2)
        # Set restrictive permissions
        os.chmod(self.config_file, 0o600)

    def get_token(self) -> Optional[str]:
        """Retrieve authentication token from config file."""
        if not self.config_file.exists():
            return None

        with open(self.config_file, "r") as f:
            config_data = json.load(f)
        return config_data.get("token")

    def get_base_url(self) -> str:
        """Retrieve base URL from config file."""
        if not self.config_file.exists():
            return "https://127.0.0.1:8000"

        with open(self.config_file, "r") as f:
            config_data = json.load(f)
        return config_data.get("base_url", "https://127.0.0.1:8000")

    def clear(self):
        """Clear saved configuration."""
        if self.config_file.exists():
            self.config_file.unlink()
