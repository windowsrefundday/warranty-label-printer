"""Shared HP portal submission and safe operator feedback."""

import re
from typing import Any

from core.models import AssetRecord
from core.vendors.hp_parser import parse_portal_text


class PortalFailure(Exception):
    """Only fixed operator-facing messages belong here."""


def portal_error(exc: Exception) -> str:
    """Avoid exposing Playwright traces, URLs or form values."""
    if isinstance(exc, PortalFailure):
        return str(exc)
    if type(exc).__name__ == "TimeoutError":
        return "HP portal timed out. Check connectivity and try again later."
    return "HP portal unavailable. Check browser setup and network access."


def submit_form(page: Any, request: str) -> AssetRecord | None:
    """Keep the optional product separate from the serial sent to HP."""
    serial, _, product = request.partition(":")
    field = page.get_by_role("textbox", name=re.compile("Serial number", re.I))
    field.wait_for(state="visible", timeout=20000)
    field.fill(serial)
    submit = page.get_by_role("button", name=re.compile("^Submit$", re.I))
    submit.click(timeout=15000)
    coverage = page.get_by_text("Coverage details", exact=True)
    sku = page.get_by_role("textbox", name=re.compile("Product number", re.I))
    error = page.get_by_role("alert").filter(has_text=re.compile(
        r"invalid|not found|unable|try again|access denied|error", re.I
    )).filter(visible=True)
    coverage.or_(sku).or_(error).filter(visible=True).first.wait_for(timeout=30000)
    if sku.is_visible():
        if not product:
            raise PortalFailure(
                "HP needs a product number. Paste HP:SERIAL:PRODUCT using the device label."
            )
        sku.fill(product)
        # The challenge alert can remain visible while HP processes the SKU.
        # It cannot signal completion. Still reject any alert on the result.
        challenge_alert = error.first.is_visible()
        submit.click(timeout=15000)
        if challenge_alert:
            coverage.wait_for(state="visible", timeout=30000)
        else:
            coverage.or_(error).filter(visible=True).first.wait_for(timeout=30000)
    if error.first.is_visible():
        raise PortalFailure("HP could not verify this device. Check the serial and product.")
    page.wait_for_url("**/warrantyresult/**", timeout=30000)
    coverage.wait_for(state="visible", timeout=20000)
    # Read the visible alerts and coverage text in one browser task.
    text = error.evaluate_all(
        "(alerts) => alerts.length ? null : document.body.innerText"
    )
    if text is None:
        raise PortalFailure("HP could not verify this device. Check the serial and product.")
    lines = [line.strip().upper() for line in text.splitlines()]
    serials = {line for line in lines if line.startswith("SERIAL:")}
    if serials != {f"SERIAL: {serial}"}:
        return None
    products = {line for line in lines if line.startswith("PRODUCT:")}
    if len(products) > 1 or (product and products != {f"PRODUCT: {product}"}):
        raise PortalFailure("HP did not confirm the supplied product number.")
    return parse_portal_text(serial, text)
