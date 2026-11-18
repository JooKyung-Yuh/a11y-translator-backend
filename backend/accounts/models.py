"""A-01: users, user_identities, user_settings, user_favorites (docs/db/schema.sql)."""
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class UserManager(BaseUserManager):
    """create_user(email, password, name=...) — the signature B/C test factories use."""

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError('email is required')
        extra.setdefault('name', email.split('@')[0])
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save(using=self._db)
        UserSettings.objects.get_or_create(user=user)  # 1:1 settings row exists from sign-up
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.update(is_staff=True, is_superuser=True)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.BigAutoField(primary_key=True, db_column='user_id')
    email = models.EmailField(max_length=255, unique=True)
    password = models.CharField(max_length=255, db_column='password_hash')
    name = models.CharField(max_length=50)
    job_title = models.CharField(max_length=50, null=True, blank=True)
    profile_image_url = models.CharField(max_length=500, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.name


class UserIdentity(models.Model):
    id = models.BigAutoField(primary_key=True, db_column='identity_id')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='identities')
    provider = models.CharField(max_length=20)
    provider_user_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'user_identities'
        constraints = [models.UniqueConstraint(fields=['provider', 'provider_user_id'], name='UQ_identity')]


class UserSettings(models.Model):
    WCAG = ['wcag_2_0_a', 'wcag_2_0_aa', 'wcag_2_1_a', 'wcag_2_1_aa', 'wcag_2_2_aa']
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, primary_key=True, related_name='settings')
    wcag_standard = models.CharField(max_length=20, default='wcag_2_1_aa')
    explain_role = models.CharField(max_length=20, default='designer')
    overlay_default = models.BooleanField(default=False)
    rescan_alert = models.BooleanField(default=True)
    default_project = models.ForeignKey('projects.Project', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    notify_mention = models.BooleanField(default=True)
    notify_resolved = models.BooleanField(default=False)
    notify_assigned = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'user_settings'


class UserFavorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='favorites')
    favorite_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'user_favorites'
        constraints = [models.UniqueConstraint(fields=['user', 'favorite_user'], name='PK_USER_FAVORITES')]
