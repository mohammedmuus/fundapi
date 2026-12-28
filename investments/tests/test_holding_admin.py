# Checks that staff can look at a client's holding in the admin but never delete it.
from decimal import Decimal

from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from funds.models import Fund
from investments.models import Holding


# Signs in a superuser, because even a superuser must not delete a holding.
class HoldingAdminTests(TestCase):
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.holding = self.create_holding("asha.mushi", "125000.0000")
        self.list_url = reverse("admin:investments_holding_changelist")
        self.delete_url = reverse("admin:investments_holding_delete", args=[self.holding.pk])
        self.client.force_login(get_user_model().objects.create_superuser(username="staff1"))

    # Saves a holding in the fund for a new client.
    def create_holding(self, username, units):
        owner = get_user_model().objects.create_user(username=username)
        return Holding.objects.create(client=owner, fund=self.fund, units=Decimal(units))

    # Reads every saved holding in full, so a changed or missing row is seen.
    def saved_holdings(self):
        return list(Holding.objects.order_by("pk").values())

    def test_posted_delete_is_forbidden(self):
        before = self.saved_holdings()
        response = self.client.post(self.delete_url, {"post": "yes"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.saved_holdings(), before)

    def test_posted_bulk_delete_deletes_neither(self):
        second = self.create_holding("neema.lyimo", "50000.0000")
        before = self.saved_holdings()
        self.client.post(
            self.list_url,
            {
                "action": "delete_selected",
                ACTION_CHECKBOX_NAME: [self.holding.pk, second.pk],
                "post": "yes",
            },
        )
        self.assertEqual(self.saved_holdings(), before)

    def test_list_shows_the_units_without_a_delete_action(self):
        response = self.client.get(self.list_url)
        self.assertContains(response, "125000.0000")
        self.assertNotContains(response, 'value="delete_selected"')

    def test_page_shows_the_units_without_a_delete_link(self):
        response = self.client.get(
            reverse("admin:investments_holding_change", args=[self.holding.pk])
        )
        self.assertContains(response, "125000.0000")
        self.assertNotContains(response, self.delete_url)

    def test_page_has_no_save_button(self):
        response = self.client.get(
            reverse("admin:investments_holding_change", args=[self.holding.pk])
        )
        self.assertNotContains(response, '<input type="submit"', status_code=200)

    def test_posted_save_is_forbidden(self):
        before = self.saved_holdings()
        response = self.client.post(
            reverse("admin:investments_holding_change", args=[self.holding.pk]),
            {"_save": "Save"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.saved_holdings(), before)
