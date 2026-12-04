"""Read the World Bank's public Procurement Notices API."""

import json
import time
from datetime import date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_URL = "https://search.worldbank.org/api/v2/procnotices"
NOTICE_URL = "https://projects.worldbank.org/en/projects-operations/procurement-detail/"
PAGE_SIZE = 100
COUNTRIES = {
    "Rwanda": "Rwanda",
    "Kenya": "Kenya",
    "Uganda": "Uganda",
    "Tanzania": "Tanzania",
    "Burundi": "Burundi",
    "Congo, Democratic Republic of": "Democratic Republic of the Congo",
}
FIELDS = (
    "id", "notice_type", "notice_status", "noticedate", "submission_date",
    "submission_deadline_date", "submission_deadline_time", "project_ctry_name",
    "project_id", "project_name", "bid_reference_no", "bid_description",
    "procurement_group", "contact_organization",
)


def publication_date(row: dict) -> date | None:
    if row.get("submission_date"):
        return date.fromisoformat(row["submission_date"][:10])
    if row.get("noticedate"):
        return datetime.strptime(row["noticedate"], "%d-%b-%Y").date()
    return None


class WorldBank:
    def __init__(self, user_agent: str):
        self.user_agent = user_agent

    def _get(self, params: dict) -> dict:
        request = Request(
            API_URL + "?" + urlencode(params),
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )
        time.sleep(0.5)
        for retry_delay in (2, 4):
            try:
                return self._read_json(request)
            except HTTPError as error:
                if error.code not in {429, 500, 502, 503, 504}:
                    raise
            except (URLError, TimeoutError):
                pass
            time.sleep(retry_delay)
        return self._read_json(request)

    @staticmethod
    def _read_json(request: Request) -> dict:
        with urlopen(request, timeout=30) as response:
            payload = json.load(response)
        if not isinstance(payload, dict):
            raise ValueError("Expected a JSON object from the World Bank API")
        return payload

    def notices(self, *, since: date | None = None, deadline_from: date | None = None):
        """Stop after the first older date in the verified descending publication sort."""
        params = {
            "format": "json",
            "srce": "both",
            "project_ctry_name_exact": "^".join(COUNTRIES),
            "fl": ",".join(FIELDS),
            "srt": "submission_date",
            "order": "desc",
            "rows": PAGE_SIZE,
        }
        if deadline_from is not None:
            params["deadline_strdate"] = deadline_from.isoformat()
        offset = 0
        previous_date = None
        while True:
            response = self._get(params | {"os": offset})
            total = int(response["total"])
            rows = response.get("procnotices", [])
            if not isinstance(rows, list) or int(response["os"]) != offset:
                raise ValueError("Unexpected World Bank pagination response")
            if not rows and offset < total:
                raise ValueError("World Bank returned an incomplete page")
            for row in rows:
                if row.get("project_ctry_name") not in COUNTRIES:
                    raise ValueError("World Bank country filter returned an unexpected country")
                published = publication_date(row)
                if published is not None:
                    if previous_date is not None and published > previous_date:
                        raise ValueError("World Bank publication sort was not descending")
                    if since is not None and published < since:
                        return
                    previous_date = published
                yield row
            offset += len(rows)
            if offset >= total:
                return
