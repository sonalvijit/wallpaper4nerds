import re
from urllib.parse import urlparse, urlunparse

SHORTCODE_PATH = re.compile(r"^/(p|reel|tv)/([A-Za-z0-9_-]+)/?$")

def validate_instagram_url(url: str) -> str:
    """Validate an Instagram media URL and return its clean canonical form."""
    if not url:
        raise ValueError("Paste an Instagram post or reel URL.")

    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL must begin with http:// or https://.")
    if parsed.hostname not in ("instagram.com", "www.instagram.com"):
        raise ValueError("Only instagram.com URLs are accepted.")

    match = SHORTCODE_PATH.match(parsed.path)
    if not match:
        raise ValueError("Supported URL formats: Instagram /p/, /reel/ or /tv/ links.")

    media_type, shortcode = match.groups()
    # Rebuild the URL without tracking parameters, query strings, or fragments.
    return f"https://www.instagram.com/{media_type}/{shortcode}/"
