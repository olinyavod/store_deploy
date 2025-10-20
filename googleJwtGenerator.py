#!/usr/bin/env python3
"""
Script for generating JWT token based on Google Service Account JSON.
Uses official Google libraries for authentication.

Usage:
    python googleJwtGenerator.py <path_to_service_account.json> [scopes] [--verbose]

Examples:
    # Generate token with default scopes
    python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json

    # Generate token with custom scopes
    python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json "https://www.googleapis.com/auth/androidpublisher"

    # Generate token with multiple scopes
    python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json "https://www.googleapis.com/auth/androidpublisher,https://www.googleapis.com/auth/cloud-platform"

    # Verbose output with additional information
    python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json --verbose
"""

import sys
import json
import os
from typing import Optional, List
from datetime import datetime, timedelta

# Check installed libraries
try:
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request
except ImportError:
    print("Error: Required Google modules not found.", file=sys.stderr)
    print("Please install them using:", file=sys.stderr)
    print("pip install google-auth google-auth-httplib2 google-auth-oauthlib", file=sys.stderr)
    sys.exit(1)


# Default scopes for Google Play Console API
DEFAULT_SCOPES = [
    'https://www.googleapis.com/auth/androidpublisher'
]


def load_service_account_info(json_path: str) -> dict:
    """
    Loads Service Account information from JSON file.
    
    Args:
        json_path: Path to JSON file with Service Account key
        
    Returns:
        Dictionary with Service Account data
        
    Raises:
        FileNotFoundError: If file not found
        json.JSONDecodeError: If file contains invalid JSON
    """
    if not os.path.exists(json_path):
        raise FileNotFoundError(f"File not found: {json_path}")
    
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON file: {e}")


def generate_jwt_token(
    service_account_json_path: str,
    scopes: Optional[List[str]] = None,
    verbose: bool = False
) -> tuple[str, datetime]:
    """
    Generates JWT access token using Google Service Account.
    
    Args:
        service_account_json_path: Path to JSON file with Service Account key
        scopes: List of scopes for token (if None, uses defaults)
        verbose: If True, prints additional information to stderr
        
    Returns:
        Tuple (access_token, expiry_time)
        
    Raises:
        Exception: On token generation error
    """
    if scopes is None:
        scopes = DEFAULT_SCOPES
    
    # Load Service Account information
    if verbose:
        print(f"Loading Service Account from: {service_account_json_path}", file=sys.stderr)
    
    sa_info = load_service_account_info(service_account_json_path)
    
    # Print Service Account information
    if verbose:
        print(f"\nService Account information:", file=sys.stderr)
        print(f"  Email: {sa_info.get('client_email', 'N/A')}", file=sys.stderr)
        print(f"  Project ID: {sa_info.get('project_id', 'N/A')}", file=sys.stderr)
        print(f"  Private Key ID: {sa_info.get('private_key_id', 'N/A')}", file=sys.stderr)
    
    # Create credentials from Service Account
    if verbose:
        print(f"\nUsing scopes:", file=sys.stderr)
        for scope in scopes:
            print(f"  - {scope}", file=sys.stderr)
    
    credentials = service_account.Credentials.from_service_account_info(
        sa_info,
        scopes=scopes
    )
    
    # Refresh token (generates JWT)
    if verbose:
        print("\nGenerating JWT token...", file=sys.stderr)
    
    request = Request()
    credentials.refresh(request)
    
    # Get access token
    access_token = credentials.token
    expiry = credentials.expiry
    
    return access_token, expiry


def print_token_info(access_token: str, expiry: datetime):
    """
    Prints token information in readable format to stderr.
    
    Args:
        access_token: Access token
        expiry: Token expiration time
    """
    print("\n" + "=" * 80, file=sys.stderr)
    print("JWT ACCESS TOKEN", file=sys.stderr)
    print("=" * 80, file=sys.stderr)
    print(access_token, file=sys.stderr)
    print("=" * 80, file=sys.stderr)
    
    # Token information
    print(f"\nCreated at: {datetime.utcnow().isoformat()}Z", file=sys.stderr)
    print(f"Expires at: {expiry.isoformat()}Z", file=sys.stderr)
    
    # Calculate time until expiration
    time_to_expiry = expiry - datetime.utcnow()
    minutes = int(time_to_expiry.total_seconds() / 60)
    print(f"Valid for: {minutes} minutes", file=sys.stderr)
    
    # Token length
    print(f"Token length: {len(access_token)} characters", file=sys.stderr)


def parse_scopes_argument(scopes_arg: str) -> List[str]:
    """
    Parses scopes argument from command line.
    
    Args:
        scopes_arg: String with scopes (comma or space separated)
        
    Returns:
        List of scopes
    """
    # Split by comma or space
    if ',' in scopes_arg:
        scopes = [s.strip() for s in scopes_arg.split(',')]
    else:
        scopes = [s.strip() for s in scopes_arg.split()]
    
    # Filter empty strings
    scopes = [s for s in scopes if s]
    
    return scopes if scopes else DEFAULT_SCOPES


def main():
    """
    Main function for processing command line arguments.
    """
    # Check arguments
    if len(sys.argv) < 2 or '--help' in sys.argv or '-h' in sys.argv:
        print("Usage: python googleJwtGenerator.py <service_account.json> [scopes] [--verbose]", file=sys.stderr)
        print("\nExamples:", file=sys.stderr)
        print("  python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json", file=sys.stderr)
        print("  python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json \"https://www.googleapis.com/auth/androidpublisher\"", file=sys.stderr)
        print("  python googleJwtGenerator.py technoupr-dfb66-0a5a5470f754.json --verbose", file=sys.stderr)
        print("\nAvailable scopes for Google Play Console:", file=sys.stderr)
        print("  - https://www.googleapis.com/auth/androidpublisher", file=sys.stderr)
        print("\nOther useful scopes:", file=sys.stderr)
        print("  - https://www.googleapis.com/auth/cloud-platform", file=sys.stderr)
        print("  - https://www.googleapis.com/auth/firebase", file=sys.stderr)
        print("\nOutput:", file=sys.stderr)
        print("  By default, only JWT token is printed to stdout", file=sys.stderr)
        print("  Use --verbose flag for additional information (prints to stderr)", file=sys.stderr)
        sys.exit(1)
    
    # Get path to JSON file
    service_account_json = sys.argv[1]
    
    # Check for verbose flag
    verbose = '--verbose' in sys.argv or '-v' in sys.argv
    
    # Get scopes (if specified)
    scopes = None
    for arg in sys.argv[2:]:
        if arg not in ['--verbose', '-v'] and not arg.startswith('-'):
            scopes = parse_scopes_argument(arg)
            break
    
    try:
        # Generate token
        access_token, expiry = generate_jwt_token(service_account_json, scopes, verbose)
        
        # Print result
        if verbose:
            print_token_info(access_token, expiry)
        
        # Output only token to stdout (for easy parsing)
        print(access_token)
        
        # Return success
        sys.exit(0)
        
    except FileNotFoundError as e:
        print(f"\n[ERROR] {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"\n[ERROR] {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\n[UNKNOWN ERROR] An unexpected error occurred: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

