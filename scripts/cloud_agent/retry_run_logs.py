"""Safe retrieval of GitHub Actions job logs across signed-URL redirects."""
from __future__ import annotations

from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _StripCrossHostAuthorization(HTTPRedirectHandler):
    """Do not forward GitHub API credentials to external artifact hosts."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is None:
            return None
        source_host = urlsplit(req.full_url).netloc.casefold()
        target_host = urlsplit(newurl).netloc.casefold()
        if source_host != target_host:
            sensitive = {"authorization", "proxy-authorization"}
            for collection in (redirected.headers, redirected.unredirected_hdrs):
                for header in tuple(collection):
                    if header.casefold() in sensitive:
                        redirected.remove_header(header)
        return redirected


def safe_urlopen(request: Request, timeout: int = 45):
    """Open a request while stripping credentials on cross-host redirects."""
    opener = build_opener(_StripCrossHostAuthorization())
    return opener.open(request, timeout=timeout)
