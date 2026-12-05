import csv
import re
from collections.abc import Iterable
from io import StringIO
from unicodedata import normalize

from appscout.catalog.read import OverviewRow


def _excel_text(value: str) -> str:
    # Spreadsheet engines may ignore leading whitespace or normalize full-width operators.
    prefix = re.sub(r"^[\s\ufeff]+", "", normalize("NFKC", value))
    if prefix.startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def catalog_csv(services: Iterable[OverviewRow]) -> bytes:
    output = StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(("Name", "Slug", "Domain", "Company", "Status", "Last checked"))
    for service in services:
        writer.writerow((
            _excel_text(service.name), service.slug, service.domain,
            _excel_text(service.company_name or ""), service.status,
            service.last_checked_at.isoformat() if service.last_checked_at else "",
        ))
    return output.getvalue().encode("utf-8-sig")
