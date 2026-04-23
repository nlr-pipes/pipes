# CLI

A command-line interface for PIPES.

## Installation

```bash
# Install the CLI tool in editable mode
pip install -e .

# Now you can use the 'pipes' command
pipes --help
```

## Dependency Management

Use [pyproject.toml](../pyproject.toml) to manage Python package dependencies for CLI.

## CLI Usage

### Login

```bash
# Login with prompts
pipes login

# Login with username and custom URL
pipes login -u myusername --url https://pipes.example.com
```

### Help

```bash
pipes --help
```


```bash
# Check login status
pipes status

# List all projects
pipes get --all

# Get a specific project by ID
pipes get 123

# Get projects in JSON format
pipes get --all --json
```

### Logout

```bash
pipes logout
```

## Publishing to PyPI

```bash
# Build the package
uv build

# Upload to PyPI
uv publish
```
