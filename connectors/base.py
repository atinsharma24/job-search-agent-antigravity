"""
Abstract base connector.  All connectors must implement fetch_jobs().
"""

from abc import ABC, abstractmethod


class BaseConnector(ABC):
    name: str = "base"

    @abstractmethod
    def fetch_jobs(self, limit: int = 10) -> list[dict]:
        """
        Return a list of normalized job dicts.

        Normalized job schema:
        {
            "source":       str,   # connector name
            "company":      str,
            "title":        str,
            "location":     str,
            "remote_type":  str,   # "remote" | "hybrid" | "onsite" | ""
            "salary":       str,
            "url":          str,   # canonical application URL
            "description":  str,
            "skills":       list[str],
            "posted_at":    str | None,   # ISO date string or None
        }
        """
        ...
