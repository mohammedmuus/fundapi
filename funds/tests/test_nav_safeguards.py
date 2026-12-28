# Checks that a NAV is above zero and that a published NAV cannot be changed or deleted.
from decimal import Decimal

from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from psycopg.errors import CheckViolation

from funds.models import Fund, FundNav


# Creates the fund and the checks that the test classes below share.
class NavTestCase(TestCase):
    def setUp(self):
        self.fund = Fund.objects.create(
            code="ICASH",
            name="iCash Fund",
            min_initial_amount=Decimal("100000.00"),
            min_subsequent_amount=Decimal("10000.00"),
        )
        self.today = timezone.localdate()

    # Saves a NAV for today, or for a number of days before it.
    def create_nav(self, status, days_ago=0):
        return FundNav.objects.create(
            fund=self.fund,
            nav_date=self.today - timezone.timedelta(days=days_ago),
            nav_per_unit=Decimal("1.4823"),
            status=status,
        )

    # Reads the saved row, so a value left only in memory cannot pass.
    def saved_nav(self, nav_id):
        return FundNav.objects.filter(pk=nav_id).values().first()


# Signs in a superuser, because even a superuser must not change a published NAV.
class NavAdminTestCase(NavTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(username="staff1"))
        self.list_url = reverse("admin:funds_fundnav_changelist")

    # Fills the whole NAV form for today, with the given values in place of the usual ones.
    def nav_form(self, **values):
        form = {
            "fund": self.fund.pk,
            "nav_date": self.today.isoformat(),
            "nav_per_unit": "1.4823",
            "status": "draft",
        }
        return form | values

    # The page must answer 403 and leave the row alone. The class sets nav and before in setUp.
    def assert_forbidden(self, response):
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.saved_nav(self.nav.pk), self.before)


# Staff enter a new NAV on the real admin page.
class NavAdminValueTests(NavAdminTestCase):
    # Sends the add form with the given NAV, already marked as published.
    def add_nav(self, nav_per_unit):
        form = self.nav_form(nav_per_unit=nav_per_unit, status="published")
        return self.client.post(reverse("admin:funds_fundnav_add"), form)

    # The page must show an error on the NAV field and save nothing.
    def assert_refused(self, response):
        self.assertEqual(response.status_code, 200, "The admin saved the NAV.")
        self.assertEqual(set(response.context["adminform"].form.errors), {"nav_per_unit"})
        self.assertFalse(FundNav.objects.exists())

    def test_zero_is_refused(self):
        self.assert_refused(self.add_nav("0.0000"))

    def test_negative_is_refused(self):
        self.assert_refused(self.add_nav("-1.4823"))

    def test_lowest_nav_is_accepted(self):
        response = self.add_nav("0.0001")
        self.assertRedirects(response, self.list_url)
        self.assertEqual(FundNav.objects.get().nav_per_unit, Decimal("0.0001"))


# The database refuses a bad NAV even when validation is skipped.
class NavDatabaseValueTests(NavTestCase):
    # The refusal must come from a check constraint and save nothing.
    def assert_database_refuses(self, nav_per_unit):
        with self.assertRaises(IntegrityError) as refusal, transaction.atomic():
            FundNav.objects.create(fund=self.fund, nav_date=self.today, nav_per_unit=nav_per_unit)
        self.assertIsInstance(refusal.exception.__cause__, CheckViolation)
        self.assertFalse(FundNav.objects.exists())

    def test_zero_is_refused(self):
        self.assert_database_refuses(Decimal("0.0000"))

    def test_negative_is_refused(self):
        self.assert_database_refuses(Decimal("-1.4823"))


# Code that saves or deletes a published NAV is refused.
class PublishedNavModelTests(NavTestCase):
    # Loads a NAV while it is a draft, then publishes it through another copy.
    def load_draft_then_publish(self):
        stale_nav = self.create_nav(FundNav.Status.DRAFT)
        published_nav = FundNav.objects.get(pk=stale_nav.pk)
        published_nav.status = FundNav.Status.PUBLISHED
        published_nav.save()
        return stale_nav

    # Saving must raise an error and leave the row alone.
    def assert_save_refused(self, nav):
        before = self.saved_nav(nav.pk)
        with self.assertRaises(ValueError):
            nav.save()
        self.assertEqual(self.saved_nav(nav.pk), before)

    # Deleting must raise an error and leave the row alone. Django clears the id on delete.
    def assert_delete_refused(self, nav):
        nav_id = nav.pk
        before = self.saved_nav(nav_id)
        with self.assertRaises(ValueError):
            nav.delete()
        self.assertEqual(self.saved_nav(nav_id), before)

    def test_changed_value_is_refused(self):
        nav = self.create_nav(FundNav.Status.PUBLISHED)
        nav.nav_per_unit = Decimal("1.5000")
        self.assert_save_refused(nav)

    def test_return_to_draft_is_refused(self):
        nav = self.create_nav(FundNav.Status.PUBLISHED)
        nav.status = FundNav.Status.DRAFT
        self.assert_save_refused(nav)

    def test_stale_draft_copy_cannot_save_over_it(self):
        nav = self.load_draft_then_publish()
        nav.nav_per_unit = Decimal("1.5000")
        self.assert_save_refused(nav)

    def test_delete_is_refused(self):
        self.assert_delete_refused(self.create_nav(FundNav.Status.PUBLISHED))

    def test_stale_draft_copy_cannot_delete_it(self):
        self.assert_delete_refused(self.load_draft_then_publish())


# Staff can look at a published NAV in the admin, and nothing more.
class PublishedNavAdminTests(NavAdminTestCase):
    def setUp(self):
        super().setUp()
        self.nav = self.create_nav(FundNav.Status.PUBLISHED)
        self.before = self.saved_nav(self.nav.pk)

    def test_page_shows_the_nav_without_an_editable_field(self):
        response = self.client.get(reverse("admin:funds_fundnav_change", args=[self.nav.pk]))
        self.assertContains(response, "1.4823")
        self.assertNotContains(response, 'name="nav_per_unit"')

    def test_posted_change_is_forbidden(self):
        response = self.client.post(
            reverse("admin:funds_fundnav_change", args=[self.nav.pk]),
            self.nav_form(nav_per_unit="1.5000", status="published"),
        )
        self.assert_forbidden(response)

    def test_posted_delete_is_forbidden(self):
        response = self.client.post(
            reverse("admin:funds_fundnav_delete", args=[self.nav.pk]), {"post": "yes"}
        )
        self.assert_forbidden(response)

    def test_bulk_delete_with_a_draft_deletes_neither(self):
        draft = self.create_nav(FundNav.Status.DRAFT, days_ago=1)
        response = self.client.post(
            self.list_url,
            {
                "action": "delete_selected",
                ACTION_CHECKBOX_NAME: [self.nav.pk, draft.pk],
                "post": "yes",
            },
        )
        self.assert_forbidden(response)
        self.assertIsNotNone(self.saved_nav(draft.pk))


# A draft stays open to staff until it is published.
class DraftNavAdminTests(NavAdminTestCase):
    def setUp(self):
        super().setUp()
        self.nav = self.create_nav(FundNav.Status.DRAFT)

    # Sends the change form of the draft, with the given values changed.
    def submit(self, **values):
        url = reverse("admin:funds_fundnav_change", args=[self.nav.pk])
        return self.client.post(url, self.nav_form(**values))

    def test_value_can_be_edited(self):
        self.assertRedirects(self.submit(nav_per_unit="1.5000"), self.list_url)
        self.assertEqual(self.saved_nav(self.nav.pk)["nav_per_unit"], Decimal("1.5000"))

    def test_draft_can_be_published(self):
        self.assertRedirects(self.submit(status="published"), self.list_url)
        self.assertEqual(self.saved_nav(self.nav.pk)["status"], FundNav.Status.PUBLISHED)

    # The refused form carries the published status, and staff must still be able to correct it.
    def test_refused_publish_keeps_the_page_editable(self):
        before = self.saved_nav(self.nav.pk)
        response = self.submit(nav_per_unit="0.0000", status="published")
        self.assertContains(response, 'name="nav_per_unit"')
        self.assertEqual(set(response.context["adminform"].form.errors), {"nav_per_unit"})
        self.assertEqual(before["status"], FundNav.Status.DRAFT)
        self.assertEqual(self.saved_nav(self.nav.pk), before)

    def test_draft_can_be_deleted(self):
        url = reverse("admin:funds_fundnav_delete", args=[self.nav.pk])
        self.assertRedirects(self.client.post(url, {"post": "yes"}), self.list_url)
        self.assertIsNone(self.saved_nav(self.nav.pk))


# Staff who may only view NAVs cannot change or delete one, even while it is a draft.
class ViewOnlyStaffNavAdminTests(NavAdminTestCase):
    def setUp(self):
        super().setUp()
        viewer = get_user_model().objects.create_user(username="viewer1", is_staff=True)
        viewer.user_permissions.add(
            Permission.objects.get(content_type__app_label="funds", codename="view_fundnav")
        )
        self.client.force_login(viewer)
        self.nav = self.create_nav(FundNav.Status.DRAFT)
        self.before = self.saved_nav(self.nav.pk)

    def test_posted_change_to_a_draft_is_forbidden(self):
        response = self.client.post(
            reverse("admin:funds_fundnav_change", args=[self.nav.pk]),
            self.nav_form(nav_per_unit="1.5000"),
        )
        self.assert_forbidden(response)

    def test_posted_delete_of_a_draft_is_forbidden(self):
        response = self.client.post(
            reverse("admin:funds_fundnav_delete", args=[self.nav.pk]), {"post": "yes"}
        )
        self.assert_forbidden(response)
