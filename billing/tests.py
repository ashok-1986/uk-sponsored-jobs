"""Payment flow. SumUp is mocked; the rule under test is that only SumUp's own checkout status unlocks a tier."""
from datetime import timedelta
from importlib import import_module
from io import StringIO
from types import SimpleNamespace
from unittest import mock
from urllib.parse import urlencode

from django.core.management import call_command
from django.test import override_settings, SimpleTestCase, TestCase
from django.urls import resolve, reverse
from django.utils import timezone

from accounts.tests import make_user
from billing.models import Entitlement, Order, Tier
from billing.tiers import TIERS, EntitlementService


def sumup_reporting(status="PAID"):
    """Patch the SumUp client: get() reports `status`, create() returns checkout chk_1."""
    client = mock.Mock()
    client.checkouts.get.return_value = SimpleNamespace(status=status)
    client.checkouts.create.return_value = SimpleNamespace(
        id="chk_1", hosted_checkout_url="https://checkout.example.test/pay"
    )
    return mock.patch("billing.views.get_sumup_client", return_value=client)


def pending_order(user, tier=Tier.DIRECTION):
    return Order.objects.create(user=user, tier=tier, amount_pence=1699, provider="sumup", provider_ref="chk_1")


class TierPriceTests(TestCase):
    def test_kickoff_prices_and_the_19_99_ceiling(self):
        prices = EntitlementService.TIER_PRICES
        self.assertEqual(prices[Tier.ENTRY], 999)
        self.assertEqual(prices[Tier.DIRECTION], 1699)
        self.assertEqual(prices[Tier.CONVERSION], 1999)
        self.assertLessEqual(max(prices.values()), 1999)

    def test_no_tier_is_above_19_99_and_only_entry_is_on_sale(self):
        for tier, spec in TIERS.items():
            self.assertLessEqual(spec.price_pence or 0, 1999, tier)
        self.assertEqual([tier for tier, spec in TIERS.items() if spec.buyable], [Tier.ENTRY])

    def test_every_tier_has_features_and_old_tiers_match_their_successors(self):
        for tier in Tier:
            self.assertIn(tier, EntitlementService.TIER_FEATURES, tier)
        for old, new in (
            (Tier.SINGLE_SCAN, Tier.ENTRY), (Tier.SCAN_CV_PACK, Tier.DIRECTION), (Tier.ACCESS_90_DAY, Tier.CONVERSION),
        ):
            self.assertEqual(EntitlementService.get_features(old), EntitlementService.get_features(new))

    def test_old_orders_keep_a_readable_label(self):
        order = pending_order(make_user(), Tier.SINGLE_SCAN)
        self.assertEqual(order.get_tier_display(), "Single Scan (old)")


class CheckoutStartTests(TestCase):
    def setUp(self):
        self.client.force_login(make_user())
        # Only Entry can be bought until the AI features behind Direction and Conversion are built.
        self.url = reverse("billing:checkout_start", args=[Tier.ENTRY])

    def test_a_get_creates_nothing(self):
        # Login sends a timed-out click back here as a GET.
        self.assertRedirects(self.client.get(self.url), reverse("jobs:shortlist"), fetch_redirect_response=False)
        self.assertFalse(Order.objects.exists())

    def test_tiers_that_are_not_built_yet_cannot_be_bought(self):
        for tier in (Tier.DIRECTION, Tier.CONVERSION, Tier.SINGLE_SCAN, Tier.SCAN_CV_PACK, Tier.ACCESS_90_DAY):
            with sumup_reporting() as get_client:
                response = self.client.post(reverse("billing:checkout_start", args=[tier]))
            self.assertEqual(response.status_code, 400, tier)
            get_client.return_value.checkouts.create.assert_not_called()
        self.assertFalse(Order.objects.exists())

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
        self.order = pending_order(self.user, Tier.CONVERSION)

    def post(self, body):
        return self.client.post(reverse("billing:sumup_webhook"), body, content_type="application/json")

    def test_paid_checkout_grants_the_ordered_tier_once(self):
        with sumup_reporting("PAID"):
            self.assertEqual(self.post({"event_type": "CHECKOUT_STATUS_CHANGED", "id": "chk_1"}).status_code, 200)
            self.post({"event_type": "CHECKOUT_STATUS_CHANGED", "id": "chk_1"})
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PAID)
        entitlement = Entitlement.objects.get(user=self.user)
        self.assertEqual(entitlement.tier, Tier.CONVERSION)
        self.assertAlmostEqual(entitlement.expires_at, timezone.now() + timedelta(days=90), delta=timedelta(minutes=1))

    def test_an_old_90_day_order_still_settles_with_90_days(self):
        old = pending_order(make_user("old@example.test"), Tier.ACCESS_90_DAY)
        old.provider_ref = "chk_old"
        old.save()
        with sumup_reporting("PAID"):
            self.post({"id": "chk_old"})
        entitlement = Entitlement.objects.get(user=old.user)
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
        self.assertContains(response, "Direction")
        self.assertTrue(Entitlement.objects.filter(user=self.user, tier=Tier.DIRECTION).exists())

    def test_success_page_only_promises_what_the_tier_includes(self):
        self.client.force_login(self.user)
        single = pending_order(self.user, tier=Tier.ENTRY)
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


class CheckoutCancelTests(TestCase):
    """The cancel page is a GET, so a link or image tag can load it. It must not change an order."""

    def setUp(self):
        self.user = make_user()
        self.order = pending_order(self.user)
        self.client.force_login(self.user)

    def test_loading_the_cancel_page_leaves_the_order_pending_so_a_later_payment_still_unlocks(self):
        response = self.client.get(reverse("billing:checkout_cancel"), {"order_id": self.order.id})
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING)
        with sumup_reporting("PAID"):
            self.client.get(f"{reverse('billing:checkout_success')}?order={self.order.id}")
        self.assertTrue(Entitlement.objects.filter(user=self.user, tier=Tier.DIRECTION).exists())

    def test_a_non_numeric_order_id_is_not_a_server_error(self):
        response = self.client.get(reverse("billing:checkout_cancel"), {"order_id": "abc"})
        self.assertEqual(response.status_code, 200)


class RescanShortlistsTests(TestCase):
    def test_nothing_is_reported_updated_because_no_shortlist_is_built_yet(self):
        Entitlement.objects.create(user=make_user(), tier=Tier.CONVERSION)
        out = StringIO()
        call_command("rescan_shortlists", stdout=out)
        self.assertIn("Processed 1 users, 0 shortlists updated", out.getvalue())


class DropGuardTests(SimpleTestCase):
    def test_a_table_with_rows_is_never_dropped(self):
        for name in (
            "billing.migrations.0005_remove_application_application_user_id_4cfcce_idx_and_more",
            "jobs.migrations.0002_delete_savedrole",
        ):
            apps = mock.Mock()
            exists = apps.get_model.return_value.objects.using.return_value.exists
            exists.return_value = True
            with self.assertRaises(RuntimeError):
                import_module(name).refuse_if_rows(apps, mock.Mock())
            exists.return_value = False
            import_module(name).refuse_if_rows(apps, mock.Mock())



class PricingPageTests(TestCase):
    def test_the_browser_may_follow_the_buy_button_to_sumup(self):
        self.assertIn("form-action 'self' https://checkout.sumup.com", self.client.get("/")["Content-Security-Policy"])

    def test_a_visitor_sees_free_and_three_paid_plans_and_no_buy_button(self):
        response = self.client.get(reverse("pricing"))
        for text in ("£9.99", "£16.99", "£19.99", "3 employers", "Up to 50 employers", "needs solicitor review",
                     "Beta students get everything free.", "Outreach email drafts (coming)"):
            self.assertContains(response, text)
        self.assertContains(response, "After the beta", count=2)
        self.assertNotContains(response, "checkout/")

    def test_only_entry_can_be_bought_and_not_twice(self):
        user = make_user()
        self.client.force_login(user)
        response = self.client.get(reverse("pricing"))
        self.assertContains(response, reverse("billing:checkout_start", args=[Tier.ENTRY]))
        self.assertContains(response, "checkout/", count=1)
        Entitlement.objects.create(user=user, tier=Tier.CONVERSION, source="beta")
        response = self.client.get(reverse("pricing"))
        self.assertNotContains(response, "checkout/")
        self.assertContains(response, "You have this")

    @override_settings(BETA_GRANTS=False)
    def test_the_beta_line_goes_with_the_beta(self):
        self.assertNotContains(self.client.get(reverse("pricing")), "Beta students")

    def test_the_menu_footer_and_terms(self):
        self.assertContains(self.client.get("/"), f'href="{reverse("pricing")}"')
        self.assertContains(self.client.get(reverse("legal:terms")), "email us within 14 days")

    def test_shortlist_filters_survive_the_trip_to_sumup_and_back(self):
        user = make_user()
        self.client.force_login(user)
        with sumup_reporting("PAID") as get_client:
            self.client.post(reverse("billing:checkout_start", args=[Tier.ENTRY]), {"location": "Leeds & York", "band": "clean"})
            back = get_client.return_value.checkouts.create.call_args.kwargs["redirect_url"]
            response = self.client.get(back.removeprefix("http://testserver"))
        self.assertContains(response, f'href="{reverse("jobs:shortlist")}?location=Leeds+%26+York&amp;band=clean"')

    def test_only_a_signed_in_student_can_start_a_checkout(self):
        url = reverse("billing:checkout_start", args=[Tier.ENTRY])
        with sumup_reporting() as get_client:
            self.assertRedirects(self.client.post(url), f"{reverse('login')}?next={url}", fetch_redirect_response=False)
        get_client.assert_not_called()

    def test_an_outage_says_nothing_was_charged(self):
        self.client.force_login(make_user())
        with mock.patch("billing.views.get_sumup_client", side_effect=None) as get_client:
            get_client.return_value.checkouts.create.side_effect = RuntimeError("down")
            response = self.client.post(reverse("billing:checkout_start", args=[Tier.ENTRY]))
        self.assertContains(response, "nothing was charged", status_code=503)

    def test_success_and_cancel_say_what_happened(self):
        user = make_user()
        self.client.force_login(user)
        order = pending_order(user, Tier.ENTRY)
        with sumup_reporting("PAID"):
            response = self.client.get(f"{reverse('billing:checkout_success')}?order={order.id}")
        self.assertContains(response, "shortlist is unlocked")
        self.assertContains(self.client.get(reverse("billing:checkout_cancel")), "Nothing was charged")


class MissedWebhookTests(TestCase):
    """The webhook never arrives (the free host was asleep): the student's return must settle the order."""

    def test_landing_on_success_settles_the_order_and_unlocks_entry(self):
        user = make_user()
        order = pending_order(user, Tier.ENTRY)
        self.client.force_login(user)
        url = f"{reverse('billing:checkout_success')}?order={order.id}"
        with sumup_reporting("PAID"):
            self.client.get(url)
            self.client.get(url)  # a refresh must not grant it twice
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PAID)
        self.assertEqual(list(Entitlement.objects.filter(user=user).values_list("tier", "order")), [(Tier.ENTRY, order.id)])
        self.assertTrue(EntitlementService.can_access(EntitlementService.tier_for(user), "shortlist"))

    def test_a_signed_out_return_asks_for_login_and_keeps_the_order(self):
        url = f"{reverse('billing:checkout_success')}?order=1"
        self.assertRedirects(
            self.client.get(url), f"{reverse('login')}?{urlencode({'next': url}, safe='/')}", fetch_redirect_response=False
        )
