from ..schema import RequestModel
from pydantic import Field


class Screening(RequestModel):
    buyer: str = Field(min_length=1)
    destination: str = Field(min_length=1)
    end_use: str = Field(min_length=1)
    evidence_reference: str = Field(min_length=1)
    restricted_party_match: bool
    unresolved_red_flags: bool
    authorization_verified: bool


def decision(screen: Screening):
    return (
        "HOLD"
        if screen.restricted_party_match
        or screen.unresolved_red_flags
        or not screen.authorization_verified
        else "REVIEWED"
    )
