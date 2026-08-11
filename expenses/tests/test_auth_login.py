from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class LoginIdentifierTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.password = "StrongPass123!"
        self.user = self.user_model.objects.create_user(
            username="testuser",
            email="TestUser@Example.com",
            ******
            is_active=True,
        )

    def test_login_success_with_username(self):
        response = self.client.post(
            reverse("login"),
            {"username": self.user.username, "password": self.password},
            follow=True,
        )
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_login_success_with_email_case_insensitive(self):
        response = self.client.post(
            reverse("login"),
            {"username": "testuser@example.COM", "password": self.password},
            follow=True,
        )
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_login_fails_with_wrong_password(self):
        response = self.client.post(
            reverse("login"),
            {"username": self.user.username, "password": "WrongPass123!"},
            follow=True,
        )
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, "didn't match")

    def test_login_fails_with_unknown_identifier(self):
        response = self.client.post(
            reverse("login"),
            {"username": "unknown_identifier", "password": self.password},
            follow=True,
        )
        self.assertFalse(response.wsgi_request.user.is_authenticated)
        self.assertContains(response, "didn't match")
