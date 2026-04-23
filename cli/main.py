"""PIPES CLI - Command-line interface for PIPES."""

import click
import requests
import json
from typing import Optional

from cli.settings import Settings
from cli.auth import login as auth_login, get_headers


settings = Settings()


@click.group()
@click.version_option(version="0.2.0")
def cli():
    """PIPES CLI - Manage your PIPES projects from the command line."""
    pass


@cli.command()
@click.option("--username", "-u", prompt=True, help="Your username")
@click.option("--password", "-p", prompt=True, hide_input=True, help="Your password")
@click.option(
    "--url",
    default="https://127.0.0.1:8000",
    help="Base URL of the PIPES instance",
)
def login(username: str, password: str, url: str):
    """Login to PIPES and save authentication token."""
    try:
        click.echo(f"Logging in to {url}...")
        token = auth_login(username, password, url)
        settings.save_token(token, url)
        click.secho("✓ Login successful! Token saved.", fg="green")
    except Exception as e:
        click.secho(f"✗ Login failed: {str(e)}", fg="red", err=True)
        raise click.Abort()


@cli.command()
def logout():
    """Logout and clear saved authentication token."""
    settings.clear()
    click.secho("✓ Logged out successfully.", fg="green")


@cli.command()
@click.argument("project_id", required=False, type=int)
@click.option("--all", "show_all", is_flag=True, help="List all projects")
@click.option("--json-output", is_flag=True, help="Output in JSON format")
def get(project_id: Optional[int], show_all: bool, json_output: bool):
    """
    Get project information.

    EXAMPLES:

        pipes get --all              # List all projects

        pipes get 123                # Get specific project by ID

        pipes get --all --json       # List all projects in JSON format
    """
    token = settings.get_token()
    if not token:
        click.secho(
            "✗ Not logged in. Please run 'pipes login' first.", fg="red", err=True
        )
        raise click.Abort()

    base_url = settings.get_base_url()
    headers = get_headers(token)

    try:
        if show_all or project_id is None:
            # List all projects
            response = requests.get(
                f"{base_url}/api/projects/", headers=headers, verify=False
            )
            response.raise_for_status()
            projects = response.json()

            if json_output:
                click.echo(json.dumps(projects, indent=2))
            else:
                if isinstance(projects, list):
                    click.secho(f"Found {len(projects)} project(s):", fg="cyan")
                    for project in projects:
                        click.echo(
                            f"  ID: {project.get('id')} - {project.get('name', 'Unnamed')}"
                        )
                else:
                    click.echo(json.dumps(projects, indent=2))
        else:
            # Get specific project
            response = requests.get(
                f"{base_url}/api/projects/{project_id}/", headers=headers, verify=False
            )
            response.raise_for_status()
            project = response.json()

            if json_output:
                click.echo(json.dumps(project, indent=2))
            else:
                click.secho(f"Project ID: {project.get('id')}", fg="cyan")
                click.echo(f"Name: {project.get('name', 'N/A')}")
                click.echo(f"Description: {project.get('description', 'N/A')}")
                # Add more fields as needed
                if not json_output:
                    click.echo("\nFull data (JSON):")
                    click.echo(json.dumps(project, indent=2))

    except requests.HTTPError as e:
        if e.response.status_code == 401:
            click.secho(
                "✗ Authentication failed. Please login again.", fg="red", err=True
            )
        elif e.response.status_code == 404:
            click.secho("✗ Project not found.", fg="red", err=True)
        else:
            click.secho(f"✗ HTTP Error: {e.response.status_code}", fg="red", err=True)
        raise click.Abort()
    except requests.RequestException as e:
        click.secho(f"✗ Request failed: {str(e)}", fg="red", err=True)
        raise click.Abort()


@cli.command()
def status():
    """Check authentication status and configuration."""
    token = settings.get_token()
    base_url = settings.get_base_url()

    if token:
        click.secho("✓ Logged in", fg="green")
        click.echo(f"Base URL: {base_url}")
        click.echo(
            f"Token: {token[:10]}...{token[-4:]}" if len(token) > 14 else "Token: ****"
        )
    else:
        click.secho("✗ Not logged in", fg="yellow")
        click.echo("Run 'pipes login' to authenticate")


if __name__ == "__main__":
    cli()
