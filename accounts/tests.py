import re
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse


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