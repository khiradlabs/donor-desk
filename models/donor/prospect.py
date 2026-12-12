"""Prospect search: an estimate of a donor's giving capacity from outside the food bank's own records.

Providers:
    mock    Invents a result from the donor ID. Looks nobody up, touches no network. Safe for demos.
    api     Empty slot for a licensed wealth-screening service.

To plug in a real service later:
    1. Write a class with the same `search(record) -> ProspectResult` method (see ApiProvider below).
    2. Register it in PROVIDERS.
    3. Run:  uv run models/donor/build_mcfb.py --prospect <name>

A real provider needs decisions this code cannot make:
    - The food bank must approve sending donor names to that service. That step is not local.
    - A person must confirm each match is the right person before the rating is trusted.
    - The service's key belongs in an environment variable, never in this file.
"""
import hashlib
import json
import os
import re
from dataclasses import dataclass, field

RATINGS = ("High", "Medium", "Standard")


@dataclass
class ProspectResult:
    constituent_id: str
    capacity_rating: str                    # High, Medium or Standard
    indicators: list = field(default_factory=list)  # short plain-language findings
    source: str = ""                        # which provider produced it
    is_mock: bool = False
    match_confirmed_by_person: bool = False  # real providers: staff tick this after checking the match

    match_confidence: str = ""              # real providers: high, medium or low
    sources: list = field(default_factory=list)  # URLs the findings came from
    note: str = ""                          # why a search gave nothing usable

    def basis(self):
        tag = "MOCK search" if self.is_mock else f"{self.source} search, UNCONFIRMED match"
        return f"{tag}: {', '.join(self.indicators)}" if self.indicators else tag


class MockProvider:
    """Invented results, repeatable for a given donor ID. Reads the ID and donor type only."""
    name = "mock"
    is_mock = True

    _PROPERTY = ["home value $300k to $500k", "home value $500k to $750k",
                 "home value $750k to $1M", "home value over $1M"]
    _ROLE = ["business owner", "company executive", "nonprofit board seat", "retired professional"]
    _ORG = ["revenue $1M to $5M", "revenue over $5M", "funds three other local charities"]

    def search(self, record):
        cid = str(record["constituent_id"])
        h = hashlib.sha256(("mock-prospect:" + cid).encode()).digest()
        roll, is_org = h[0] / 255.0, record.get("constituent_type") not in ("Individual", "Household")
        if roll < 0.12:
            rating = "High"
        elif roll < 0.40:
            rating = "Medium"
        else:
            rating = "Standard"
        indicators = []
        if rating != "Standard":
            if is_org:
                indicators.append(self._ORG[h[1] % len(self._ORG)])
            else:
                top = len(self._PROPERTY)
                idx = (2 + h[1] % 2) if rating == "High" else (h[1] % 2)
                indicators.append(self._PROPERTY[min(idx, top - 1)])
                if rating == "High" or h[2] % 2:
                    indicators.append(self._ROLE[h[2] % len(self._ROLE)])
        return ProspectResult(cid, rating, indicators, source="mock", is_mock=True)


class ApiProvider:
    """Placeholder for a real wealth-screening or public-records service. Not implemented on purpose."""
    name = "api"
    is_mock = False

    def __init__(self):
        self.key = os.environ.get("PROSPECT_API_KEY", "")

    def search(self, record):
        # A real version would send record["display_name"] and an address to the service here,
        # map its answer to High / Medium / Standard, and return a ProspectResult with is_mock=False.
        raise NotImplementedError(
            "No real prospect-search service is connected yet. Use --prospect mock, or supply ratings "
            "with --wealth <file>. See the notes at the top of models/donor/prospect.py.")


PROVIDERS = {"mock": MockProvider, "api": ApiProvider}


def get_provider(name):
    if name not in PROVIDERS:
        raise SystemExit(f"--prospect: unknown provider '{name}'. Choose from: {', '.join(PROVIDERS)}")
    return PROVIDERS[name]()


def stronger(a, b):
    """The higher of two ratings."""
    return a if RATINGS.index(a) <= RATINGS.index(b) else b
