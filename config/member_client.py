from django.test import Client

from accounts.models import User


class MemberClient(Client):
    """Browses as a signed-in account with no profile unless the test signs in someone else first."""

    signed = False

    def request(self, **request):
        if not self.signed:
            self.force_login(User.objects.get_or_create(email="member@example.test", defaults={"is_active": True})[0])
        return super().request(**request)

    def force_login(self, user, backend=None):
        self.signed = True
        super().force_login(user, backend)

    def logout(self):
        self.signed = True
        super().logout()
