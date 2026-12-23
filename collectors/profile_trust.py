"""Source policy for profile fields, independent of artist identity matching."""
from urllib.parse import urlsplit


def candidate_only(url):
    host = (urlsplit(url or "").hostname or "").rstrip(".")
    return host == "dbkpop.com" or host.endswith(".dbkpop.com")
