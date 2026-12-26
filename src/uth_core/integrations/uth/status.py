import httpx

from uth_core.integrations.uth import moodle, portal
from uth_core.integrations.uth.transport import BorrowedTransport
from uth_core.modules.sessions import Provider


async def reachable(pool: httpx.AsyncBaseTransport, provider: Provider) -> bool:
    """Check reachability without login, user cookies or redirects."""
    url = (
        portal.ORIGIN + "/api/v1/lichhoc/ngay"
        if provider == Provider.PORTAL
        else moodle.ORIGINS[provider] + "/login/index.php"
    )
    headers = (
        {"User-Agent": portal.USER_AGENT, "Accept": "application/json"}
        if provider == Provider.PORTAL
        else {"Accept": moodle.HTML_ACCEPT}
    )
    transport = BorrowedTransport(pool, provider, "status")
    response = await transport.handle_async_request(httpx.Request("GET", url, headers=headers))
    try:
        if response.headers.get("cf-mitigated", "").lower() == "challenge":
            return False
        if provider == Provider.PORTAL:
            return response.status_code in (200, 401)
        return response.status_code == 200
    finally:
        await response.aclose()
