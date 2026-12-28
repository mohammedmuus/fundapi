# Checks the largest subscription a fund allows, in the admin page and in the database.
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils.html import escape
from psycopg.errors import CheckViolation

from funds.models import Fund

CEILING = Decimal("1000000000.00")


# Creates the fund and the checks that the test classes below share.
class FundLimitTestCase(TestCase):
    # The two minimums differ, so a wrong comparison cannot pass by luck.
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )

    # Changes the saved fund without validation, to prepare a case.
    def set_limits(self, **limits):
        Fund.objects.filter(pk=self.fund.pk).update(**limits)

    # Reads the saved row, so a value left only in memory cannot pass.
    def saved_fund(self):
        return Fund.objects.filter(pk=self.fund.pk).values().get()


# A fund that states no maximum gets the ceiling.
class FundDefaultLimitTests(FundLimitTestCase):
    def test_new_fund_gets_the_ceiling_as_its_maximum(self):
        self.assertEqual(self.saved_fund().get("max_subscription_amount"), CEILING)


# Staff change the limits on the real admin page, signed in as a superuser.
class FundAdminLimitTests(FundLimitTestCase):
    # Opens the change page of the shared fund as a superuser.
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(username="staff1"))
        self.url = reverse("admin:funds_fund_change", args=[self.fund.pk])

    # Sends the whole change form, with the given limits in place of the saved ones.
    def submit(self, **limits):
        form = {
            "code": "ICASH",
            "name": "iCash Fund",
            "description": "",
            "min_initial_amount": "100000.00",
            "min_subsequent_amount": "10000.00",
            "max_subscription_amount": "1000000000.00",
            "is_active": "on",
        }
        return self.client.post(self.url, form | limits)

    # The page must accept the form and the row must hold the new limits.
    def assert_saved(self, response, **limits):
        self.assertRedirects(response, reverse("admin:funds_fund_changelist"))
        saved = self.saved_fund()
        for field, amount in limits.items():
            self.assertEqual(saved.get(field), Decimal(amount), field)

    # The page must show an error about the limits in plain words and leave the row alone.
    def assert_refused(self, response, before):
        self.assertEqual(response.status_code, 200, "The admin saved the fund.")
        errors = response.context["adminform"].form.errors
        limit_fields = {
            "__all__",
            "max_subscription_amount",
            "min_initial_amount",
            "min_subsequent_amount",
        }
        self.assertTrue(errors)
        self.assertLessEqual(set(errors), limit_fields)
        for messages in errors.values():
            for message in messages:
                self.assertContains(response, escape(message))
                self.assertNotIn("Constraint", message)
        self.assertEqual(self.saved_fund(), before)

    def test_maximum_can_be_lowered(self):
        response = self.submit(max_subscription_amount="500000.00")
        self.assert_saved(response, max_subscription_amount="500000.00")

    def test_maximum_exactly_at_the_ceiling_is_accepted(self):
        self.set_limits(max_subscription_amount=Decimal("500000.00"))
        response = self.submit(max_subscription_amount="1000000000.00")
        self.assert_saved(response, max_subscription_amount="1000000000.00")

    def test_maximum_one_cent_above_the_ceiling_is_refused(self):
        before = self.saved_fund()
        response = self.submit(max_subscription_amount="1000000000.01")
        self.assert_refused(response, before)

    def test_maximum_equal_to_the_initial_minimum_is_accepted(self):
        response = self.submit(max_subscription_amount="100000.00")
        self.assert_saved(response, max_subscription_amount="100000.00")

    def test_maximum_one_cent_below_the_initial_minimum_is_refused(self):
        before = self.saved_fund()
        response = self.submit(max_subscription_amount="99999.99")
        self.assert_refused(response, before)

    def test_maximum_equal_to_the_subsequent_minimum_is_accepted(self):
        limits = {
            "min_initial_amount": "10000.00",
            "min_subsequent_amount": "100000.00",
            "max_subscription_amount": "100000.00",
        }
        self.assert_saved(self.submit(**limits), **limits)

    def test_maximum_one_cent_below_the_subsequent_minimum_is_refused(self):
        self.set_limits(
            min_initial_amount=Decimal("10000.00"), min_subsequent_amount=Decimal("100000.00")
        )
        before = self.saved_fund()
        response = self.submit(
            min_initial_amount="10000.00",
            min_subsequent_amount="100000.00",
            max_subscription_amount="99999.99",
        )
        self.assert_refused(response, before)

    def test_raising_the_initial_minimum_above_the_maximum_is_refused(self):
        before = self.saved_fund()
        response = self.submit(min_initial_amount="1000000000.01")
        self.assert_refused(response, before)

    def test_raising_the_subsequent_minimum_above_the_maximum_is_refused(self):
        before = self.saved_fund()
        response = self.submit(min_subsequent_amount="1000000000.01")
        self.assert_refused(response, before)


# The database refuses bad limits even when validation is skipped.
class FundDatabaseLimitTests(FundLimitTestCase):
    # The refusal must come from a check constraint and leave the row alone.
    def assert_database_refuses(self, **limits):
        before = self.saved_fund()
        with self.assertRaises(IntegrityError) as refusal, transaction.atomic():
            self.set_limits(**limits)
        self.assertIsInstance(refusal.exception.__cause__, CheckViolation)
        self.assertEqual(self.saved_fund(), before)

    def test_maximum_one_cent_above_the_ceiling_is_refused(self):
        self.assert_database_refuses(max_subscription_amount=Decimal("1000000000.01"))

    def test_maximum_one_cent_below_the_initial_minimum_is_refused(self):
        self.assert_database_refuses(max_subscription_amount=Decimal("99999.99"))

    def test_maximum_one_cent_below_the_subsequent_minimum_is_refused(self):
        self.set_limits(
            min_initial_amount=Decimal("10000.00"), min_subsequent_amount=Decimal("100000.00")
        )
        self.assert_database_refuses(max_subscription_amount=Decimal("99999.99"))
