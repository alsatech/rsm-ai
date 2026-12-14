from rest_framework.permissions import BasePermission

from apps.users.models import User

ROLES_RH = (User.Rol.ADMINISTRADOR, User.Rol.SUPERADMIN)


class PuedeVerRH(BasePermission):
    """Todo el módulo de RH (datos personales, bancarios, médicos, préstamos) es solo
    para administrador y superadmin. Minerva es la usuaria principal."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.rol in ROLES_RH)
