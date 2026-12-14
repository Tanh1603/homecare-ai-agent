"""Typed HomeCare Java REST clients."""

from homecare_ai.clients.homecare.booking import BookingClient
from homecare_ai.clients.homecare.client import GatewayResult, HomeCareClient
from homecare_ai.clients.homecare.commerce import CommerceClient
from homecare_ai.clients.homecare.errors import ReadStatus
from homecare_ai.clients.homecare.household import HouseholdClient
from homecare_ai.clients.homecare.provider import ConfirmedArea, ProviderClient
from homecare_ai.clients.homecare.review import ReviewClient


class HomeCareClients:
    """Domain clients sharing one scoped and bounded transport."""

    def __init__(self, transport: HomeCareClient) -> None:
        self.transport = transport
        self.household = HouseholdClient(transport)
        self.provider = ProviderClient(transport)
        self.booking = BookingClient(transport)
        self.review = ReviewClient(transport)
        self.commerce = CommerceClient(transport)

    @property
    def calls(self) -> int:
        return self.transport.calls


__all__ = [
    "BookingClient",
    "CommerceClient",
    "ConfirmedArea",
    "GatewayResult",
    "HomeCareClient",
    "HomeCareClients",
    "HouseholdClient",
    "ProviderClient",
    "ReadStatus",
    "ReviewClient",
]
