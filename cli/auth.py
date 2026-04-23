"""Authentication utilities for PIPES CLI."""

import requests
from typing import Optional
import urllib3

# Disable SSL warnings for development (localhost with self-signed cert)
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def login(
    username: str, password: str, base_url: str = "https://127.0.0.1:8000"
) -> Optional[str]:
    """
    Authenticate with the PIPES API.

    Args:
        username: User's username
        password: User's password
        base_url: Base URL of the API

    Returns:
        Authentication token if successful, None otherwise
    """
    try:
        response = requests.post(
            f"{base_url}/api/auth/login/",
            json={"username": username, "password": password},
            verify=False,  # For development with self-signed certs
        )
        response.raise_for_status()
        data = response.json()
        return data.get("token") or data.get("access_token") or data.get("key")
    except requests.RequestException as e:
        raise Exception(f"Login failed: {str(e)}")


def get_headers(token: str) -> dict:
    """
    Get HTTP headers with authentication token.

    Args:
        token: Authentication token

    Returns:
        Dictionary of HTTP headers
    """
    return {"Authorization": f"Token {token}", "Content-Type": "application/json"}
