"""
Views for SumUp payment integration.

SumUp's rule, which this module follows: never trust a notification or a redirect.
Re-read the checkout from SumUp before changing an order (sync_order).
"""
import json
import logging
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.decorators import login_not_required, login_required
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from sumup import Sumup

from accounts import feedback
from billing.models import Order, Tier, Entitlement
from billing.tiers import TIERS, EntitlementService, display_price
from jobs.views.roles import FREE_EMPLOYERS, PAID_EMPLOYERS

logger = logging.getLogger(__name__)


def shortlist_filters(params) -> dict:
    """The shortlist's location and match-quality filters, carried through checkout so they survive payment."""
    return {key: params[key][:100] for key in ("location", "band") if params.get(key)}


def get_sumup_client():
    """Get configured SumUp client."""
    return Sumup(api_key=settings.SUMUP_API_KEY)


@login_not_required
@require_GET
def pricing(request):
    def plan(tier):
        spec = TIERS[tier]
        return {"tier": tier, "name": tier.label, "price": display_price(tier), "buyable": spec.buyable,
                "points": [line.format(free=FREE_EMPLOYERS, paid=PAID_EMPLOYERS) for line in spec.points]}

    return render(request, "billing/pricing.html", {
        "free": plan(Tier.FREE),
        "plans": [plan(tier) for tier in (Tier.ENTRY, Tier.DIRECTION, Tier.CONVERSION)],
        "has_entry": EntitlementService.can_access(EntitlementService.tier_for(request.user), "shortlist"),
        "beta": settings.BETA_GRANTS,
        "entry_price": display_price(Tier.ENTRY),
        "card": feedback.card(request, "pricing", f"Would you pay {display_price(Tier.ENTRY)} for this?"),
    })


@login_required
@require_http_methods(["GET", "POST"])
def checkout_start(request, tier: str):
    """Create a SumUp checkout session for the given tier. Only a POST does."""
    # A GET is what login sends after a session timed out under the button: back to the button, nothing created.
    if request.method == "GET":
        return redirect("jobs:shortlist")
    if tier not in dict(Tier.choices):
        return JsonResponse({"error": "Invalid tier"}, status=400)

    if tier == Tier.FREE:
        return redirect("jobs:shortlist")

    if not TIERS[tier].buyable:
        return JsonResponse({"error": "Not yet available"}, status=400)

    amount_pence = EntitlementService.get_price(tier)
    if not amount_pence:
        return JsonResponse({"error": "Invalid tier"}, status=400)

    # Create order
    order = Order.objects.create(
        user=request.user,
        tier=tier,
        amount_pence=amount_pence,
        currency="GBP",
        status=Order.Status.PENDING,
    )

    # Create SumUp checkout
    sumup = get_sumup_client()
    checkout_reference = f"uksp-{order.id}-{timezone.now().timestamp()}"

    try:
        checkout = sumup.checkouts.create(
            checkout_reference=checkout_reference,
            amount=amount_pence / 100.0,  # SumUp expects amount in major currency units
            currency="GBP",  # sumup.types.Currency is a Literal type, not an enum
            merchant_code=settings.SUMUP_MERCHANT_CODE,
            description=f"Bridgenauts - {Tier(tier).label}",
            # return_url is SumUp's server-to-server callback; redirect_url is where the payer's browser lands.
            return_url=request.build_absolute_uri(reverse("billing:sumup_webhook")),
            redirect_url=request.build_absolute_uri(
                f"{reverse('billing:checkout_success')}?{urlencode({'order': order.id, **shortlist_filters(request.POST)})}"
            ),
            hosted_checkout={"enabled": True},
        )
    except Exception as e:
        logger.error(f"SumUp checkout creation failed: {e}")
        order.status = Order.Status.FAILED
        order.save()
        error = "The payment service is unavailable, so nothing was charged. Try again later."
        return render(request, "billing/checkout_error.html", {"error": error}, status=503)

    # Store checkout ID on order
    order.provider = "sumup"
    order.provider_ref = checkout.id
    order.save(update_fields=["provider", "provider_ref"])

    # Redirect to SumUp hosted checkout
    return redirect(checkout.hosted_checkout_url)


def sync_order(order: Order) -> Order:
    """Read the checkout's status from SumUp and settle a pending order. Safe to call repeatedly."""
    if order.status != Order.Status.PENDING or not order.provider_ref:
        return order

    status = get_sumup_client().checkouts.get(order.provider_ref).status

    with transaction.atomic():
        # Lock the row: the webhook and the payer's redirect can arrive together.
        order = Order.objects.select_for_update().get(pk=order.pk)
        if order.status != Order.Status.PENDING:
            return order
        if status == "PAID":
            order.status = Order.Status.PAID
            days = EntitlementService.get_features(order.tier)["rescans_days"]
            expires_at = timezone.now() + timedelta(days=days) if days else None
            Entitlement.objects.update_or_create(
                user=order.user, tier=order.tier, defaults={"order": order, "expires_at": expires_at, "source": "purchase"}
            )
        elif status in ("FAILED", "EXPIRED"):
            order.status = Order.Status.FAILED
        else:
            return order  # still PENDING at SumUp
        order.save(update_fields=["status", "updated_at"])
    return order


@login_not_required
@csrf_exempt
@require_POST
def sumup_webhook(request):
    """SumUp's checkout callback. Only the checkout id is used; sync_order re-reads the rest
    from SumUp, so a forged call cannot mark anything paid."""
    try:
        checkout_id = str(json.loads(request.body)["id"])
    except (ValueError, KeyError, TypeError):
        return HttpResponse(status=400)

    order = Order.objects.filter(provider="sumup", provider_ref=checkout_id).first()
    if order:
        try:
            sync_order(order)
        except Exception:
            logger.exception("SumUp sync failed for order %s", order.pk)
            return HttpResponse(status=503)  # non-2xx, so SumUp tries again later
    return HttpResponse(status=200)


@login_required
@require_GET
def checkout_success(request):
    """Where SumUp sends the payer back. Shows the status SumUp reports, not what the URL claims."""
    try:
        order = Order.objects.get(pk=int(request.GET.get("order", "")), user=request.user)
    except (ValueError, Order.DoesNotExist):
        return render(request, "billing/checkout_error.html", {"error": "We couldn't find that order."}, status=404)

    try:
        order = sync_order(order)
    except Exception:
        logger.exception("SumUp sync failed for order %s", order.pk)

    if order.status == Order.Status.PAID:
        context = {"tier": order.get_tier_display(), "cv_pack": EntitlementService.can_access(order.tier, "cv_pack")}
        context["filters"] = urlencode(shortlist_filters(request.GET))
        return render(request, "billing/checkout_success.html", context)
    if order.status == Order.Status.PENDING:
        error = "Your payment is still processing. Refresh this page in a minute."
    else:
        error = "The payment did not go through, so nothing was unlocked."
    return render(request, "billing/checkout_error.html", {"error": error})


@login_required
@require_GET
def checkout_cancel(request):
    """The payer left the checkout. A GET can be triggered by a link, so it changes nothing:
    sync_order settles the order from SumUp's own status."""
    return render(request, "billing/checkout_cancel.html")
