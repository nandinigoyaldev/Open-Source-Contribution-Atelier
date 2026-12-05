from django.apps import AppConfig


class RbacConfig(AppConfig):
    name = "apps.rbac"

    def ready(self):
        from apps.rbac.cache import connect_role_permissions

        connect_role_permissions()
        import apps.rbac.signals
