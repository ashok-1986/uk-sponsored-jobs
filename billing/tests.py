"""Payment flow. SumUp is mocked; the rule under test is that only SumUp's own checkout status unlocks a tier."""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from django.urls import resolve, reverse
from django.utils import timezone

from accounts.tests import make_user
from billing.models import Entitlement, Order, Tier


def sumup_reporting(status="PAID"):
    """Patch the SumUp client: get() reports `status`, create() returns checkout chk_1."""
    client = mock.Mock()
    client.checkouts.get.return_value = SimpleNamespace(status=status)
    client.checkouts.create.return_value = SimpleNamespace(
        id="chk_1", hosted_checkout_url="https://checkout.example.test/pay"
    )
    return mock.patch("billing.views.get_sumup_client", return_value=client)


def pending_order(user, tier=Tier.SCAN_CV_PACK):
    return Order.objects.create(user=user, tier=tier, amount_pence=1699, provider="sumup", provider_ref="chk_1")


class CheckoutStartTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        self.url = reverse("billing:checkout_start", args=[Tier.SINGLE_SCAN])

    def test_a_get_creates_nothing(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertFalse(Order.objects.exists())

    def test_tiers_that_are_not_built_yet_cannot_be_bought(self):
        with sumup_reporting() as get_client:
            response = self.client.post(reverse("billing:checkout_start", args=[Tier.ACCESS_90_DAY]))
        self.assertEqual(response.status_code, 400)
        get_client.return_value.checkouts.create.assert_not_called()
        self.assertFalse(Order.objects.exists())

    def test_cv_pack_is_sold_at_16_99(self):
        with sumup_reporting() as get_client:
            response = self.client.post(reverse("billing:checkout_start", args=[Tier.SCAN_CV_PACK]))
        order = Order.objects.get()
        self.assertEqual((order.tier, order.amount_pence), (Tier.SCAN_CV_PACK, 1699))
        self.assertEqual(get_client.return_value.checkouts.create.call_args.kwargs["amount"], 16.99)
        self.assertRedirects(response, "https://checkout.example.test/pay", fetch_redirect_response=False)

    def test_post_creates_order_and_sends_payer_to_sumup(self):
        with sumup_reporting() as get_client:
            response = self.client.post(self.url)
        order = Order.objects.get()
        self.assertEqual((order.amount_pence, order.provider_ref), (999, "chk_1"))
        self.assertRedirects(response, "https://checkout.example.test/pay", fetch_redirect_response=False)
        sent = get_client.return_value.checkouts.create.call_args.kwargs
        self.assertTrue(sent["return_url"].endswith(reverse("billing:sumup_webhook")))
        self.assertTrue(sent["redirect_url"].endswith(f"{reverse('billing:checkout_success')}?order={order.id}"))

    def test_success_and_cancel_are_not_read_as_tiers(self):
        self.assertEqual(resolve("/billing/checkout/success/").url_name, "checkout_success")
        self.assertEqual(resolve("/billing/checkout/cancel/").url_name, "checkout_cancel")


class WebhookTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.order = pending_order(self.user, Tier.ACCESS_90_DAY)

    def post(self, body):
        return self.client.post(reverse("billing:sumup_webhook"), body, content_type="application/json")

    def test_paid_checkout_grants_the_ordered_tier_once(self):
        with sumup_reporting("PAID"):
            self.assertEqual(self.post({"event_type": "CHECKOUT_STATUS_CHANGED", "id": "chk_1"}).status_code, 200)
            self.post({"event_type": "CHECKOUT_STATUS_CHANGED", "id": "chk_1"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)
        entitlement = Entitlement.objects.get(user=self.user)
        self.assertEqual(entitlement.tier, Tier.ACCESS_90_DAY)
        self.assertAlmostEqual(entitlement.expires_at, timezone.now() + timedelta(days=90), delta=timedelta(minutes=1))

    def test_a_forged_body_cannot_mark_an_order_paid(self):
        with sumup_reporting("PENDING"):
            self.post({"id": "chk_1", "status": "PAID"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING)
        self.assertFalse(Entitlement.objects.exists())

    def test_failed_checkout_fails_the_order(self):
        with sumup_reporting("FAILED"):
            self.post({"id": "chk_1"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.FAILED)
        self.assertFalse(Entitlement.objects.exists())

    def test_malformed_bodies_are_rejected(self):
        for body in ("not json", "[1]", "{}"):
            self.assertEqual(self.post(body).status_code, 400, body)

    def test_sumup_outage_asks_sumup_to_retry(self):
        with mock.patch("billing.views.get_sumup_client", side_effect=RuntimeError("down")):
            self.assertEqual(self.post({"id": "chk_1"}).status_code, 503)


class CheckoutSuccessTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.order = pending_order(self.user)
        self.url = f"{reverse('billing:checkout_success')}?order={self.order.id}"

    def test_paid_order_shows_success(self):
        self.client.force_login(self.user)
        with sumup_reporting("PAID"):
            response = self.client.get(self.url)
        self.assertTemplateUsed(response, "billing/checkout_success.html")
        self.assertContains(response, "Scan + CV Pack")
        self.assertTrue(Entitlement.objects.filter(user=self.user, tier=Tier.SCAN_CV_PACK).exists())

    def test_success_page_only_promises_what_the_tier_includes(self):
        self.client.force_login(self.user)
        single = pending_order(self.user, tier=Tier.SINGLE_SCAN)
        single.provider_ref = "chk_2"
        single.save()
        with sumup_reporting("PAID"):
            plain = self.client.get(f"{reverse('billing:checkout_success')}?order={single.id}")
            with_cv = self.client.get(self.url)
        self.assertNotContains(plain, "CV Pack")
        self.assertContains(with_cv, "the CV Pack")

    def test_pending_order_does_not_claim_success(self):
        self.client.force_login(self.user)
        with sumup_reporting("PENDING"):
            response = self.client.get(self.url)
        self.assertTemplateUsed(response, "billing/checkout_error.html")
        self.assertContains(response, "still processing")

    def test_another_users_order_is_not_found(self):
        self.client.force_login(make_user("student2@example.test"))
        with sumup_reporting("PAID") as get_client:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)
        get_client.return_value.checkouts.get.assert_not_called()
        self.assertFalse(Entitlement.objects.exists())
