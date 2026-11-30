import logging
import threading
from datetime import datetime, timezone
from typing import Optional, Any
import httpx
from app.models import CustomerInDB, UserInDB
from app.database import get_users_collection

logger = logging.getLogger("app.webhook")

def _send_http_post(url: str, payload: dict[str, Any], event_name: str) -> None:
    """Send an HTTP POST request to a webhook URL in a safe background context."""
    try:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "CustomerHub-Webhook/1.0",
            "X-CustomerHub-Event": event_name,
        }
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(url, json=payload, headers=headers)
            logger.info("Webhook %s sent to %s -> Status %s", event_name, url, resp.status_code)
    except Exception as exc:
        logger.warning("Failed to dispatch webhook %s to %s: %s", event_name, url, str(exc))

def dispatch_customer_webhook(
    customer: CustomerInDB,
    user: Optional[UserInDB] = None,
    event: str = "customer.created",
    async_dispatch: bool = True,
) -> Optional[str]:
    """
    Dispatch customer payload to the user's/platform's configured webhook URL.
    Dispatched after customer lead is received or updated.
    """
    webhook_url = None
    target_username = None

    # 1. Resolve webhook URL from user object if provided
    if user and user.webhook_url:
        webhook_url = user.webhook_url.strip()
        target_username = user.username

    # 2. Resolve from customer 'from' source if user not passed
    if not webhook_url and customer.from_source:
        try:
            col = get_users_collection()
            user_doc = col.find_one({"username": {"$regex": f"^{customer.from_source.strip()}$", "$options": "i"}})
            if user_doc and user_doc.get("webhook_url"):
                webhook_url = user_doc["webhook_url"].strip()
                target_username = user_doc.get("username")
        except Exception as e:
            logger.warning("Error fetching webhook URL for source %s: %s", customer.from_source, str(e))

    if not webhook_url:
        return None

    payload = {
        "event": event,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "platform": target_username or customer.from_source or "Customer",
        "customer": {
            "id": customer.id,
            "phone": customer.phone,
            "name": customer.name,
            "email": customer.email,
            "city": customer.city,
            "state": customer.state,
            "address": customer.address,
            "landmark": customer.landmark,
            "pincode": customer.pincode,
            "profile": customer.profile,
            "from": customer.from_source,
            "data_percentage": customer.data_percentage,
            "data": customer.data,
            "created_at": customer.created_at.isoformat() if customer.created_at else None,
            "updated_at": customer.updated_at.isoformat() if customer.updated_at else None,
        }
    }

    if async_dispatch:
        thread = threading.Thread(
            target=_send_http_post,
            args=(webhook_url, payload, event),
            daemon=True,
            name=f"webhook-dispatch-{customer.id}"
        )
        thread.start()
    else:
        _send_http_post(webhook_url, payload, event)

    return webhook_url

def send_test_webhook(webhook_url: str, username: str = "Platform") -> dict[str, Any]:
    """Send a test ping to verify webhook URL accessibility."""
    if not webhook_url or not (webhook_url.startswith("http://") or webhook_url.startswith("https://")):
        return {"success": False, "error": "Invalid webhook URL scheme. Must start with http:// or https://"}

    payload = {
        "event": "webhook.test",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "message": f"Test webhook event successfully received for platform: {username}",
        "sample_customer": {
            "id": "674000000000000000000001",
            "phone": "+919876543210",
            "name": "Sample Customer",
            "email": "customer@example.com",
            "city": "jaipur",
            "state": "rajasthan",
            "address": "vaishali nagar",
            "landmark": "near central park",
            "pincode": "302021",
            "profile": None,
            "from": username,
            "data_percentage": 90,
            "data": {"sample": True},
        }
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "CustomerHub-Webhook/1.0",
        "X-CustomerHub-Event": "webhook.test",
    }
    try:
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(webhook_url, json=payload, headers=headers)
            is_success = 200 <= resp.status_code < 300
            return {
                "success": is_success,
                "status_code": resp.status_code,
                "response_text": resp.text[:300] if resp.text else "(empty body)",
            }
    except Exception as exc:
        return {
            "success": False,
            "status_code": None,
            "error": str(exc),
        }
