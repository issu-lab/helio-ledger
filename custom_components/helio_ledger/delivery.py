"""Independent delivery with a local fallback for each failed transport."""

import logging

from homeassistant.components import persistent_notification
from homeassistant.helpers import entity_registry as er


async def deliver(hass, config, report, identifier):
    failed = []
    for domain, target in (
        ("notify", config.get("notification_target")),
        ("smtp", config.get("email_targets")),
    ):
        if not target:
            continue
        data = {
            "entity_id": target,
            "title": report["title"],
            "message": report["message"],
        }
        service = "send_message"
        if domain == "smtp":
            data["html"] = report["html"]
        else:
            data["message"] = report["brief"]
            if target.startswith("action:notify."):
                service = target.removeprefix("action:notify.")
                del data["entity_id"]
                target = []
        try:
            for entity_id in target if isinstance(target, list) else [target]:
                entity = er.async_get(hass).async_get(entity_id)
                if (
                    hass.states.get(entity_id) is None
                    or hass.states.is_state(entity_id, "unavailable")
                    or (domain == "smtp" and (not entity or entity.platform != "smtp"))
                ):
                    raise ValueError("Destination unavailable")
            await hass.services.async_call(domain, service, data, blocking=True)
        except Exception:
            failed.append(domain)
            logging.getLogger(__name__).warning("Delivery failed on %s", domain)
            persistent_notification.async_create(
                hass,
                report["message"],
                title=f"{report['title']} · {domain} ⚠",
                notification_id=f"helio_ledger_{identifier}_{domain}",
            )
    return failed
