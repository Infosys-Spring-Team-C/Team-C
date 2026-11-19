"""Live CRM connectivity check for Salesforce (Option A) and HubSpot.

Read-only by default:

    python scripts/check_crm_integration.py

It reads credentials from the environment / local ``.env`` via
``backend.config`` and performs a single authenticated GET against each
configured provider.  Nothing secret is printed.  A ``403`` from HubSpot is
reported together with the granular scopes the key is missing.

To prove real writes, pass ``--write``.  That creates one contact (Salesforce
Lead), one task and one deal (Salesforce Opportunity) per provider and prints
the external record IDs.  It only runs when ``CRM_LIVE_ENABLED=true``, so it
cannot mutate a CRM by accident.

Exit codes: 0 = every configured provider answered, 1 = at least one failed.
"""
from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

# Running a file inside scripts/ puts scripts/ on sys.path, not the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.config import get_settings
from backend.services.crm_transport import CRMTransportError, transport_for

SAMPLE = {
    "company_name": "SalesGenie Live Check",
    "contact_name": "Dana Scully",
    "email": "dana.scully@salesgenie-demo.com",
    "phone": "+1 555 0100",
    "industry": "Software",
    "company_size": "51-200",
    "annual_revenue": 1200000,
    "lifecycle_stage": "qualified",
    "website": "https://salesgenie-check.example",
    "activity": "SalesGenie live connectivity check",
}


def _get(url: str, headers: dict[str, str]) -> tuple[int, str]:
    request = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - report the type, never the token
        return 0, f"{type(exc).__name__}: {exc}"


def _detail(body: str, limit: int = 500) -> str:
    return " ".join(str(body or "").split())[:limit]


def check_hubspot() -> bool:
    settings = get_settings()
    if not settings.hubspot_access_token:
        print("HubSpot: HUBSPOT_ACCESS_TOKEN is not configured")
        return False
    url = f"{settings.hubspot_base_url.rstrip('/')}/crm/v3/objects/contacts?limit=1"
    status, body = _get(
        url,
        {
            "Authorization": f"Bearer {settings.hubspot_access_token}",
            "Accept": "application/json",
        },
    )
    print(f"HubSpot  GET /crm/v3/objects/contacts -> {status}")
    if status != 200:
        print(f"  {_detail(body)}")
        return False
    return True


def check_salesforce() -> bool:
    settings = get_settings()
    if not settings.salesforce_instance_url or not settings.salesforce_access_token:
        print(
            "Salesforce: SALESFORCE_INSTANCE_URL and SALESFORCE_ACCESS_TOKEN "
            "must both be configured"
        )
        return False
    url = (
        f"{settings.salesforce_instance_url.rstrip('/')}"
        f"/services/data/v{settings.salesforce_api_version}/sobjects/"
    )
    status, body = _get(
        url,
        {
            "Authorization": f"Bearer {settings.salesforce_access_token}",
            "Accept": "application/json",
        },
    )
    print(f"Salesforce GET /services/data/v{settings.salesforce_api_version}/sobjects/ -> {status}")
    if status != 200:
        print(f"  {_detail(body)}")
        return False
    return True


def write_records(provider: str) -> None:
    transport = transport_for(provider)
    if transport is None:
        print(
            f"{provider}: live transport is not enabled. Set CRM_LIVE_ENABLED=true "
            "and the provider credentials before using --write."
        )
        return
    for record_type in ("contact", "activity", "deal"):
        try:
            result = transport.send(record_type, SAMPLE)
        except CRMTransportError as exc:
            print(
                f"{provider} {record_type}: FAILED "
                f"(http={exc.status_code}, retryable={exc.retryable}) {exc}"
            )
            continue
        print(
            f"{provider} {record_type}: OK "
            f"id={result.get('external_record_id')} http={result.get('http_status')}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="create one real contact/lead, task and deal per configured provider",
    )
    parser.add_argument(
        "--provider",
        choices=["salesforce", "hubspot"],
        help="limit the check to one provider",
    )
    args = parser.parse_args()

    settings = get_settings()
    print(f"CRM_LIVE_ENABLED={settings.crm_live_enabled}")
    providers = [args.provider] if args.provider else ["salesforce", "hubspot"]

    ok = True
    for provider in providers:
        if provider == "salesforce":
            ok = check_salesforce() and ok
        else:
            ok = check_hubspot() and ok

    if args.write:
        for provider in providers:
            write_records(provider)

    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
