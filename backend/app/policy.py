import hashlib
import json
from datetime import UTC, datetime


class PolicyError(ValueError):
    pass


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def eligible(state, kind, target):
    if kind == "reprocess_billing_event":
        billing = state["billing"]
        event = billing["event"]
        if billing["payment_status"] != "succeeded":
            raise PolicyError("Payment is not confirmed. Check the payment record before restoring access.")
        if billing["expected_plan"] != "Pro":
            raise PolicyError("The payment record does not specify Pro. Review the subscription records.")
        if state["plan"] != "Free":
            raise PolicyError("The account is no longer on Free. Check its current access before retrying.")
        if not event:
            raise PolicyError("The billing event is missing. Review the payment and event history.")
        if event["id"] != target:
            raise PolicyError("This billing event does not match the proposed repair.")
        if event["status"] != "failed":
            raise PolicyError("The billing event has not failed. Check its current status.")
        if not event["retryable"] or event["error"] not in ("503", "timeout"):
            raise PolicyError("This billing error cannot be retried. An operator must review it.")
    elif kind == "retry_delivery":
        delivery = state["delivery"]
        event = delivery["event"]
        if delivery["integration_status"] != "active":
            raise PolicyError("The integration is inactive. Check its status before retrying delivery.")
        if not delivery["configuration_valid"]:
            raise PolicyError("The endpoint configuration is invalid. Correct it before retrying delivery.")
        if not event or event["id"] != target:
            raise PolicyError("The delivery event is missing or does not match the proposed retry.")
        if event["status"] != "failed":
            raise PolicyError("This delivery has not failed. Check its current status.")
        if event["error"] in ("401", "403"):
            raise PolicyError("The destination rejected the credentials. Check authentication before retrying.")
        if not event["retryable"] or event["error"] not in ("429", "503", "timeout"):
            raise PolicyError("This delivery error cannot be retried. An operator must review it.")
        try:
            retry_after = datetime.fromisoformat(event["retry_after"].replace("Z", "+00:00"))
            if retry_after.tzinfo is None:
                raise ValueError("Timezone required")
        except (KeyError, TypeError, ValueError, AttributeError):
            raise PolicyError("The destination cooldown is unknown. Confirm when another attempt is allowed.") from None
        if retry_after > datetime.now(UTC):
            raise PolicyError("The destination cooldown has not elapsed. Wait before retrying.")
    else:
        raise PolicyError("Unknown action.")


def proposal(state, kind, target):
    eligible(state, kind, target)
    return {
        "kind": kind,
        "target_id": target,
        "account_id": state["id"],
        "expected_version": state["version"],
        "expected_effect": "Restore Pro access without another charge."
        if kind == "reprocess_billing_event"
        else "Retry this event once and check the destination response.",
    }
