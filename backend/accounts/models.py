from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create(self, email, password, **extra):
        if not email:
            raise ValueError('email is required')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra):
        extra.setdefault('is_staff', False)
        extra.setdefault('is_superuser', False)
        return self._create(email, password, **extra)

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault('is_staff', True)
        extra.setdefault('is_superuser', True)
        return self._create(email, password, **extra)


class User(AbstractUser):
    """users: email login; Google-only accounts have an unusable password."""
    username = None
    first_name = None
    last_name = None
    email = models.EmailField(max_length=255, unique=True)
    name = models.CharField(max_length=50)
    job_title = models.CharField(max_length=50, null=True, blank=True)
    profile_image_url = models.CharField(max_length=500, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']
    objects = UserManager()

    class Meta:
        db_table = 'users'

    def __str__(self):
        return self.email


class UserIdentity(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='identities')
    provider = models.CharField(max_length=20)
    provider_user_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'user_identities'
        constraints = [models.UniqueConstraint(fields=['provider', 'provider_user_id'], name='uq_identity')]


class UserSettings(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True, related_name='settings')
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
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='favorites')
    favorite_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'user_favorites'
        constraints = [models.UniqueConstraint(fields=['user', 'favorite_user'], name='uq_user_favorite')]
