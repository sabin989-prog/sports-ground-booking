import re
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from datetime import timedelta
from unittest.mock import patch
from django.utils import timezone


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            "anna", "anna@x.com", "OldPass-12345"
        )

    def test_full_reset_flow(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "anna@x.com"})
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https?://[^/\s]+(/\S+)", mail.outbox[0].body).group(1)

        response = self.client.get(link, follow=True)
        self.assertEqual(response.status_code, 200)
        set_url = response.redirect_chain[-1][0]

        new = "BrandNew-Pass-4821"
        response = self.client.post(set_url, {"new_password1": new, "new_password2": new})
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new))

    def test_unknown_email_sends_nothing_but_looks_the_same(self):
        response = self.client.post(
            reverse("accounts:password_reset"), {"email": "nobody@x.com"}
        )
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)


class EmailVerificationTests(TestCase):
    def register(self):
        return self.client.post(reverse("accounts:register"), {
            "username": "newbie", "email": "newbie@x.com", "phone": "",
            "password1": "Sturdy-Pass-7391", "password2": "Sturdy-Pass-7391",
        })

    def link_from(self, message):
        return re.search(r"https?://[^/\s]+(/\S+)", message.body).group(1)

    def user(self):
        return get_user_model().objects.get(username="newbie")

    def test_register_sends_a_verification_email(self):
        self.register()
        self.assertFalse(self.user().email_verified)
        self.assertIsNotNone(self.user().email_verification_sent_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["newbie@x.com"])
        self.assertIn("/accounts/verify/", mail.outbox[0].body)

    def test_verification_link_verifies_the_user(self):
        self.register()
        self.client.logout()
        self.client.get(self.link_from(mail.outbox[0]))
        self.assertTrue(self.user().email_verified)

    def test_bad_or_expired_link_is_rejected(self):
        self.register()
        link = self.link_from(mail.outbox[0])
        self.client.get("/accounts/verify/garbage/")
        with patch("accounts.tokens.MAX_AGE", -1):
            self.client.get(link)
        self.assertFalse(self.user().email_verified)

    def test_link_for_an_old_email_address_is_rejected(self):
        self.register()
        link = self.link_from(mail.outbox[0])
        get_user_model().objects.filter(username="newbie").update(email="other@x.com")
        self.client.get(link)
        self.assertFalse(self.user().email_verified)

    def test_resend_is_rate_limited(self):
        self.register()
        mail.outbox.clear()
        self.client.post(reverse("accounts:resend_verification"))
        self.assertEqual(len(mail.outbox), 0)
        get_user_model().objects.filter(username="newbie").update(
            email_verification_sent_at=timezone.now() - timedelta(minutes=5)
        )
        self.client.post(reverse("accounts:resend_verification"))
        self.assertEqual(len(mail.outbox), 1)

    def test_changing_email_resets_verification_and_sends_a_new_link(self):
        user = get_user_model().objects.create_user(
            "anna", "anna@x.com", "OldPass-12345", email_verified=True
        )
        self.client.force_login(user)
        self.client.post(reverse("accounts:profile"), {
            "first_name": "", "last_name": "", "email": "new@x.com", "phone": "",
        })
        user.refresh_from_db()
        self.assertFalse(user.email_verified)
        self.assertEqual(user.email, "new@x.com")
        self.assertEqual(mail.outbox[-1].to, ["new@x.com"])

    def test_verified_user_gets_no_resend(self):
        user = get_user_model().objects.create_user(
            "anna", "anna@x.com", "OldPass-12345", email_verified=True
        )
        self.client.force_login(user)
        self.client.post(reverse("accounts:resend_verification"))
        self.assertEqual(len(mail.outbox), 0)