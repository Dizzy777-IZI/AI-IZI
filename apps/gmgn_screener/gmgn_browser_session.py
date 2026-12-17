#!/usr/bin/env python3
"""Open GMGN in an isolated, user-controlled Playwright browser profile.

This tool only opens a visible browser and reads visible page text after the
user explicitly presses Enter. It does not automate authentication, inspect
network/API traffic, export cookies, or interact with wallets or trading UI.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_URL = "https://gmgn.ai/profile/SageBacktestedShrew?chain=sol"
MAX_TEXT_CHARS = 12_000


def validate_gmgn_url(value: str) -> str:
    """Allow only HTTPS URLs on the exact GMGN host."""
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid GMGN URL") from exc

    if (
        parsed.scheme.lower() != "https"
        or (parsed.hostname or "").lower() != "gmgn.ai"
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
    ):
        raise ValueError("Only HTTPS URLs on the exact gmgn.ai host are allowed")
    return value


def profile_directory() -> Path:
    """Keep browser cookies/session state outside the repository."""
    return Path.home() / ".izi" / "gmgn-playwright-profile"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Open a dedicated local Chromium profile for manual GMGN inspection."
    )
    parser.add_argument("--url", default=DEFAULT_URL, help="HTTPS URL on gmgn.ai only")
    args = parser.parse_args(argv)

    try:
        target_url = validate_gmgn_url(args.url)
    except ValueError as exc:
        print(f"URL rejected: {exc}", file=sys.stderr)
        return 2

    try:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            'Playwright is missing. Install with: '
            'python -m pip install -e ".[gmgn-browser]"',
            file=sys.stderr,
        )
        return 2

    profile = profile_directory()
    profile.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            profile.chmod(0o700)
        except OSError:
            print("Warning: could not enforce 0700 profile-directory permissions.")

    context = None
    try:
        with sync_playwright() as playwright:
            # A dedicated Playwright-managed Chromium profile is used. Never
            # point this at the user's regular Chrome/Edge profile directory.
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                headless=False,
                accept_downloads=False,
                viewport={"width": 1440, "height": 960},
                locale="en-US",
                args=["--disable-extensions"],
            )

            page = context.pages[0] if context.pages else context.new_page()
            print(f"Opening: {target_url}")
            try:
                response = page.goto(
                    target_url,
                    wait_until="domcontentloaded",
                    timeout=60_000,
                )
                if response is not None:
                    print(f"Initial HTTP status: {response.status}")
            except PlaywrightError as exc:
                # Do not print the full exception: some browser errors contain
                # URLs or request details that should not be copied to chat.
                print(f"Navigation did not finish cleanly ({type(exc).__name__}).")
                print("Inspect the visible browser and continue only if the page is expected.")

            print()
            print("Browser profile:", profile)
            print("Sign in manually on GMGN only if needed.")
            print("Do not connect Phantom, sign messages, approve anything, or trade.")
            print("If a CAPTCHA/security challenge appears, do not automate or bypass it.")
            input("When the GMGN page is ready, press Enter to print visible page text... ")

            pages = context.pages
            active_page = pages[-1] if pages else page
            current_host = (urlsplit(active_page.url).hostname or "").lower()
            print()
            print("Page title:", active_page.title())
            print("Current URL:", active_page.url)

            if current_host != "gmgn.ai":
                print("Text capture skipped: the active page is not on the exact gmgn.ai host.")
            else:
                try:
                    visible_text = active_page.locator("body").inner_text(timeout=15_000)
                except PlaywrightError as exc:
                    print(f"Could not read visible page text ({type(exc).__name__}).")
                else:
                    print()
                    print("----- BEGIN VISIBLE PAGE TEXT (review before sharing) -----")
                    print(visible_text[:MAX_TEXT_CHARS])
                    if len(visible_text) > MAX_TEXT_CHARS:
                        print(f"[Output truncated at {MAX_TEXT_CHARS} characters.]")
                    print("----- END VISIBLE PAGE TEXT -----")
                    print("The text may contain wallet addresses or account-specific information.")
                    print("Redact anything private before sharing it outside this PC.")

            input("Press Enter to close the browser. The dedicated local profile remains saved... ")
            return 0
    except KeyboardInterrupt:
        print("\nStopped by user.")
        return 130
    except PlaywrightError as exc:
        print(
            "Could not start or use the dedicated browser "
            f"({type(exc).__name__}). Close any process using this profile and retry.",
            file=sys.stderr,
        )
        return 1
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
