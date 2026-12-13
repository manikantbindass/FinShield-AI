import re
from datetime import UTC, datetime

import httpx

NVD_ENDPOINT = "https://services.nvd.nist.gov/rest/json/cves/2.0"
CVE_PATTERN = r"^CVE-[0-9]{4}-[0-9]{4,19}$"


class UnverifiedSeverity(ValueError):
    pass


def severity_record(cve_id, payload):
    records = payload.get("vulnerabilities") if isinstance(payload, dict) else None
    if not isinstance(records, list) or len(records) != 1 or not isinstance(records[0], dict):
        raise UnverifiedSeverity("NVD did not return a unique record for this CVE.")
    record = records[0].get("cve")
    if not isinstance(record, dict) or record.get("id") != cve_id:
        raise UnverifiedSeverity("NVD returned a mismatched record.")
    status = record.get("vulnStatus")
    if (
        not isinstance(status, str)
        or not status.strip()
        or status.strip().casefold().startswith(("reject", "reserved"))
    ):
        raise UnverifiedSeverity("NVD returned a rejected or incomplete record.")
    metrics = record.get("metrics")
    if isinstance(metrics, dict):
        for version in ("4.0", "3.1", "3.0"):
            entries = metrics.get("cvssMetricV" + version.replace(".", ""))
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict) or entry.get("type") != "Primary":
                    continue
                data = entry.get("cvssData")
                source = entry.get("source")
                if not isinstance(data, dict) or data.get("version") != version:
                    continue
                score = data.get("baseScore")
                if (
                    type(score) in (int, float)
                    and 0 <= score <= 10
                    and round(score, 1) == score
                    and isinstance(source, str)
                    and source.strip()
                ):
                    return {
                        "cve_id": cve_id,
                        "url": f"https://nvd.nist.gov/vuln/detail/{cve_id}",
                        "source": source,
                        "cvss_version": version,
                        "base_score": score,
                        "retrieved_at": datetime.now(UTC).isoformat(),
                    }
    raise UnverifiedSeverity("NVD has no supported primary CVSS score for this CVE.")


def lookup_severity(cve_id):
    if not re.fullmatch(CVE_PATTERN, cve_id):
        raise UnverifiedSeverity("Provide a valid CVE identifier.")
    response = httpx.get(
        NVD_ENDPOINT,
        params={"cveIds": cve_id},
        timeout=8,
        follow_redirects=False,
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise UnverifiedSeverity("NVD returned an unreadable record.") from exc
    return severity_record(cve_id, payload)
