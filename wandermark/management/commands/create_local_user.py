from getpass import getpass

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError


class Command(BaseCommand):
    help = "Create a local WanderMark user with a password entered interactively."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--staff", action="store_true", help="Allow this account to use the management pages.")

    def handle(self, *args, **options):
        User = get_user_model()
        username = User.normalize_username(options["username"].strip())
        user = User(username=username, is_staff=options["staff"])
        try:
            user.full_clean(exclude=["password"])
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        password = getpass("密码：")
        if password != getpass("再次输入密码："):
            raise CommandError("两次输入的密码不一致。")
        try:
            password_validation.validate_password(password, user)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        user.set_password(password)
        try:
            user.save()
        except IntegrityError as error:
            raise CommandError("此用户名已存在。") from error
        self.stdout.write(self.style.SUCCESS(f"已创建账号 {username}。"))
