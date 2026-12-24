from django.core.management.base import BaseCommand

from people.demo import build_ravi
from people.models import User


class Command(BaseCommand):
    help = "Create (or rebuild) a sample account you can sign in to: ravi@example.com / cricket-and-chai"

    def handle(self, **options):
        User.objects.filter(email="ravi@example.com").delete()
        build_ravi(User.objects.create_user("ravi@example.com", "cricket-and-chai"))
        self.stdout.write(self.style.SUCCESS("Ready. Sign in as ravi@example.com with the password cricket-and-chai"))
