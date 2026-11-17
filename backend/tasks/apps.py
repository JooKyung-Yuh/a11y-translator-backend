from django.apps import AppConfig


class TasksConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'tasks'

    def ready(self):
        from scans.signals import scan_completed

        from .services import on_scan_completed

        scan_completed.connect(on_scan_completed, dispatch_uid='tasks.generate_on_scan_completed')
