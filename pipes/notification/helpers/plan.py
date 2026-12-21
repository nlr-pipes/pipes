"""Email plans: what an email is, who may receive it, and the one send path (ADR 0044).

A `build_*` function returns `EmailPlan`s; the preview renders them and `send_plans`
sends them, so the two cannot disagree. The server applies
`settings.PIPES_NOTIFICATION_CONTROLLED` itself, whatever the page posted.
"""
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from django.conf import settings
from django.core.mail import EmailMessage

from pipes.notification.helpers.addresses import unique_addresses
from pipes.notification.helpers.sender import fail_safe

logger = logging.getLogger(__name__)


@dataclass
class RecipientGroup:
    """Addresses that are ticked or unticked together. `fixed` groups are always sent."""
    key: str
    label: str
    addresses: list[str]
    fixed: bool = False
    default_ticked: bool = False


@dataclass
class EmailPlan:
    key: str
    subject: str
    body: str
    html: bool
    to: list[RecipientGroup] = field(default_factory=list)
    cc: list[RecipientGroup] = field(default_factory=list)
    preview_body: bool = True
    per_recipient: bool = False


def controlled() -> bool:
    return bool(getattr(settings, 'PIPES_NOTIFICATION_CONTROLLED', True))


def ticked(group: RecipientGroup) -> bool:
    return group.fixed or not controlled() or group.default_ticked


def parse_selection(post) -> set[str]:
    return {value.strip().lower() for value in post.getlist('recipients') if value and value.strip()}


def _chosen(groups: Iterable[RecipientGroup], selection: set[str]) -> list[str]:
    chosen = []
    everyone = not controlled()
    for group in groups:
        for address in group.addresses:
            if group.fixed or everyone or address.strip().lower() in selection:
                chosen.append(address)
    return chosen


def resolve(plan: EmailPlan, selection: set[str]) -> tuple[list[str], list[str]]:
    """Final (to, cc): false mode uses everything, true mode fixed groups plus selected addresses."""
    to = unique_addresses(_chosen(plan.to, selection))
    cc = unique_addresses(_chosen(plan.cc, selection), exclude=to)
    return to, cc


@fail_safe(lambda message: f'email (to={message.to}, subject={message.subject})')
def _send(message) -> bool:
    message.send()
    return True


def send_plans(plans: Iterable[EmailPlan], selection: set[str]) -> list[str]:
    """Send every plan for the resolved recipients; return the lower-cased addresses emailed."""
    emailed = []
    for plan in plans:
        to, cc = resolve(plan, selection)
        if not to:
            # Cc becomes To only when someone chose a Cc recipient; a fixed Cc (the acting admin)
            # alone never makes a message.
            chosen_cc = unique_addresses(_chosen([g for g in plan.cc if not g.fixed], selection))
            if not chosen_cc:
                continue
            to, cc = cc, []
        batches = [([address], cc) for address in to] if plan.per_recipient else [(to, cc)]
        for batch_to, batch_cc in batches:
            message = EmailMessage(plan.subject, plan.body, None, batch_to, cc=batch_cc)
            if plan.html:
                message.content_subtype = 'html'
            if _send(message):
                emailed.extend(a.strip().lower() for a in batch_to + batch_cc)
    return unique_addresses(emailed)


def safe_build(builder, *args, **kwargs):
    """Run a plan builder; a failure is logged and gives no plan (never blocks the action)."""
    try:
        plan = builder(*args, **kwargs)
    except Exception:
        logger.exception('Failed to build email plan with %s', getattr(builder, '__name__', builder))
        return None
    return plan
