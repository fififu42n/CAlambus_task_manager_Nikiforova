from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Task

User = get_user_model()


class BaseTaskTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user("alice", password="pass-12345-x")
        cls.bob = User.objects.create_user("bob", password="pass-12345-x")
        cls.alice_task = Task.objects.create(owner=cls.alice, title="Задача Алисы")
        cls.bob_task = Task.objects.create(owner=cls.bob, title="Задача Боба")

    def login_alice(self):
        self.client.login(username="alice", password="pass-12345-x")


class AuthRequiredTests(BaseTaskTestCase):
    def test_pages_require_login(self):
        urls = [
            reverse("tasks:list"),
            reverse("tasks:new"),
            reverse("tasks:edit", args=[self.alice_task.id]),
            reverse("tasks:delete", args=[self.alice_task.id]),
            reverse("tasks:toggle", args=[self.alice_task.id]),
        ]
        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse("users:login")))

    def test_home_is_public(self):
        self.assertEqual(self.client.get(reverse("index")).status_code, 200)


class OwnershipTests(BaseTaskTestCase):
    def test_list_shows_only_own_tasks(self):
        self.login_alice()
        response = self.client.get(reverse("tasks:list"))
        self.assertContains(response, "Задача Алисы")
        self.assertNotContains(response, "Задача Боба")

    def test_owner_set_automatically_on_create(self):
        self.login_alice()
        response = self.client.post(
            reverse("tasks:new"),
            {"title": "Новая", "description": "", "priority": "high"},
        )
        self.assertRedirects(response, reverse("tasks:list"))
        task = Task.objects.get(title="Новая")
        self.assertEqual(task.owner, self.alice)
        self.assertEqual(task.priority, Task.Priority.HIGH)

    def test_owner_cannot_be_forged_through_post(self):
        self.login_alice()
        self.client.post(
            reverse("tasks:new"),
            {"title": "Подделка", "priority": "normal", "owner": self.bob.id},
        )
        self.assertEqual(Task.objects.get(title="Подделка").owner, self.alice)

    def test_cannot_edit_foreign_task(self):
        self.login_alice()
        url = reverse("tasks:edit", args=[self.bob_task.id])
        self.assertEqual(self.client.get(url).status_code, 404)
        response = self.client.post(url, {"title": "Взлом", "priority": "low"})
        self.assertEqual(response.status_code, 404)
        self.bob_task.refresh_from_db()
        self.assertEqual(self.bob_task.title, "Задача Боба")

    def test_cannot_delete_foreign_task(self):
        self.login_alice()
        url = reverse("tasks:delete", args=[self.bob_task.id])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.assertTrue(Task.objects.filter(id=self.bob_task.id).exists())

    def test_cannot_toggle_foreign_task(self):
        self.login_alice()
        url = reverse("tasks:toggle", args=[self.bob_task.id])
        self.assertEqual(self.client.post(url).status_code, 404)
        self.bob_task.refresh_from_db()
        self.assertFalse(self.bob_task.completed)

    def test_missing_id_returns_404(self):
        self.login_alice()
        for name in ("edit", "delete"):
            with self.subTest(name=name):
                url = reverse(f"tasks:{name}", args=[99999])
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(
            self.client.post(reverse("tasks:toggle", args=[99999])).status_code, 404
        )


class ToggleAndDeleteTests(BaseTaskTestCase):
    def test_toggle_completed_and_back(self):
        self.login_alice()
        url = reverse("tasks:toggle", args=[self.alice_task.id])
        self.client.post(url)
        self.alice_task.refresh_from_db()
        self.assertTrue(self.alice_task.completed)
        self.client.post(url)
        self.alice_task.refresh_from_db()
        self.assertFalse(self.alice_task.completed)

    def test_toggle_via_get_not_allowed(self):
        self.login_alice()
        response = self.client.get(reverse("tasks:toggle", args=[self.alice_task.id]))
        self.assertEqual(response.status_code, 405)
        self.alice_task.refresh_from_db()
        self.assertFalse(self.alice_task.completed)

    def test_delete_via_get_does_not_delete(self):
        self.login_alice()
        response = self.client.get(reverse("tasks:delete", args=[self.alice_task.id]))
        self.assertEqual(response.status_code, 200)  # страница подтверждения
        self.assertTrue(Task.objects.filter(id=self.alice_task.id).exists())

    def test_delete_via_post_deletes(self):
        self.login_alice()
        response = self.client.post(reverse("tasks:delete", args=[self.alice_task.id]))
        self.assertRedirects(response, reverse("tasks:list"))
        self.assertFalse(Task.objects.filter(id=self.alice_task.id).exists())

    def test_toggle_requires_csrf_token(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        client.login(username="alice", password="pass-12345-x")
        response = client.post(reverse("tasks:toggle", args=[self.alice_task.id]))
        self.assertEqual(response.status_code, 403)


class FormAndModelTests(BaseTaskTestCase):
    def test_invalid_due_date_shows_form_error_not_500(self):
        self.login_alice()
        response = self.client.post(
            reverse("tasks:new"),
            {"title": "Плохая дата", "priority": "normal", "due_date": "не дата"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors.get("due_date"))
        self.assertFalse(Task.objects.filter(title="Плохая дата").exists())

    def test_edit_saves_due_date_and_priority(self):
        self.login_alice()
        response = self.client.post(
            reverse("tasks:edit", args=[self.alice_task.id]),
            {
                "title": "Задача Алисы",
                "priority": "low",
                "due_date": "2030-01-15T10:30",
            },
        )
        self.assertRedirects(response, reverse("tasks:list"))
        self.alice_task.refresh_from_db()
        self.assertEqual(self.alice_task.priority, "low")
        self.assertIsNotNone(self.alice_task.due_date)

    def test_defaults_and_str(self):
        self.assertEqual(self.alice_task.priority, Task.Priority.NORMAL)
        self.assertFalse(self.alice_task.completed)
        self.assertEqual(str(self.alice_task), "Задача Алисы")

    def test_is_overdue(self):
        past = timezone.now() - timedelta(days=1)
        task = Task.objects.create(owner=self.alice, title="Старая", due_date=past)
        self.assertTrue(task.is_overdue)
        task.completed = True
        self.assertFalse(task.is_overdue)


class OrderingTests(BaseTaskTestCase):
    def test_list_ordering(self):
        now = timezone.now()
        Task.objects.all().delete()
        done = Task.objects.create(owner=self.alice, title="done", completed=True, priority="high")
        no_due = Task.objects.create(owner=self.alice, title="no_due", priority="high")
        soon = Task.objects.create(
            owner=self.alice, title="soon", priority="high", due_date=now + timedelta(days=1)
        )
        later = Task.objects.create(
            owner=self.alice, title="later", priority="high", due_date=now + timedelta(days=5)
        )
        normal = Task.objects.create(owner=self.alice, title="normal", priority="normal")
        low = Task.objects.create(owner=self.alice, title="low", priority="low")
        self.login_alice()
        response = self.client.get(reverse("tasks:list"))
        titles = [t.title for t in response.context["tasks"]]
        self.assertEqual(titles, ["soon", "later", "no_due", "normal", "low", "done"])


class UsersTests(TestCase):
    def test_register_logs_user_in(self):
        response = self.client.post(
            reverse("users:register"),
            {
                "username": "newuser",
                "password1": "very-Strong-pass-77",
                "password2": "very-Strong-pass-77",
            },
        )
        self.assertRedirects(response, reverse("tasks:list"))
        self.assertTrue(User.objects.filter(username="newuser").exists())
        self.assertEqual(self.client.get(reverse("tasks:list")).status_code, 200)

    def test_logout_only_by_post(self):
        User.objects.create_user("u", password="pass-12345-x")
        self.client.login(username="u", password="pass-12345-x")
        self.assertEqual(self.client.get(reverse("users:logout")).status_code, 405)
        self.assertEqual(self.client.get(reverse("tasks:list")).status_code, 200)
        self.client.post(reverse("users:logout"))
        self.assertEqual(self.client.get(reverse("tasks:list")).status_code, 302)

    def test_login_page_available(self):
        self.assertEqual(self.client.get(reverse("users:login")).status_code, 200)
