"""Email plans: what an email is, who may receive it, and the one send path (ADR 0044).

A `build_*` function returns `EmailPlan`s; the preview renders them and `send_plans`
sends them, so the two cannot disagree. The server decides who is emailed from
`settings.PIPES_ENVIRONMENT` and the acting user (`recipient_mode`), whatever the page posted.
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
    role: str = ''   # short tag shown beside the name in the preview (Contact, Admin, ...)
    scope: str = ''  # makes the same address a separate choice per scope (one item of several)

    def token(self, address: str) -> str:
        """What a ticked box posts for `address`: the address, or `scope|address` for a scoped group."""
        return f'{self.scope}|{address}' if self.scope else address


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
    # Emailed to everyone in the plan in every environment, like prod. For an address the user typed
    # on purpose (an invitation), not one read from stored, possibly copied, data.
    unrestricted: bool = False


ALL, CHOOSE, NONE = 'all', 'choose', 'none'


def recipient_mode(user) -> str:
    """Who may be emailed for an action by `user` (ADR 0044).

    `all`: prod, everyone in the plan is emailed. `choose`: any other environment and a
    superuser, only the addresses they tick are emailed. `none`: any other environment and
    anyone else, no notification email is sent at all (even with real delivery set up).
    An unknown environment name counts as not prod.
    """
    if getattr(settings, 'PIPES_ENVIRONMENT', 'local') == 'prod':
        return ALL
    return CHOOSE if getattr(user, 'is_superuser', False) and getattr(user, 'is_active', False) else NONE


def plan_mode(plan: EmailPlan, user) -> str:
    """The mode that applies to `plan`: `all` for an unrestricted plan, else `recipient_mode(user)`."""
    return ALL if plan.unrestricted else recipient_mode(user)


def ticked(group: RecipientGroup, mode: str) -> bool:
    if mode == NONE:
        return False
    return group.fixed or mode == ALL or group.default_ticked


def parse_selection(post) -> set[str]:
    return {value.strip().lower() for value in post.getlist('recipients') if value and value.strip()}


def _chosen(groups: Iterable[RecipientGroup], selection: set[str], mode: str) -> list[str]:
    chosen = []
    if mode == NONE:
        return chosen
    for group in groups:
        for address in group.addresses:
            if group.fixed or mode == ALL or group.token(address).strip().lower() in selection:
                chosen.append(address)
    return chosen


def resolve(plan: EmailPlan, selection: set[str], user) -> tuple[list[str], list[str]]:
    """Final (to, cc): `all` uses everything, `choose` fixed groups plus selected addresses, `none` nobody."""
    mode = plan_mode(plan, user)
    to = unique_addresses(_chosen(plan.to, selection, mode))
    cc = unique_addresses(_chosen(plan.cc, selection, mode), exclude=to)
    return to, cc


@fail_safe(lambda message: f'email (to={message.to}, subject={message.subject})')
def _send(message) -> bool:
    message.send()
    return True


def send_plans(plans: Iterable[EmailPlan], selection: set[str], user) -> list[str]:
    """Send every plan for the resolved recipients; return the lower-cased addresses emailed."""
    emailed = []
    for plan in plans:
        mode = plan_mode(plan, user)
        to, cc = resolve(plan, selection, user)
        if not to:
            # Cc becomes To only when someone chose a Cc recipient; a fixed Cc (the acting admin)
            # alone never makes a message.
            chosen_cc = unique_addresses(_chosen([g for g in plan.cc if not g.fixed], selection, mode))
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
