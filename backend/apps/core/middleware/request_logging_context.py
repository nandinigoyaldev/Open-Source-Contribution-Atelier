from contextvars import ContextVar

from asgiref.sync import iscoroutinefunction, markcoroutinefunction
from django.urls import Resolver404, resolve

from apps.core.middleware.request_id import get_request_id
from apps.core.tenant import get_current_tenant_id

_REQUEST_LOG_CONTEXT = ContextVar("request_log_context", default={})


get_request_log_context = _REQUEST_LOG_CONTEXT.get


def _context_for_request(request):
    context = {}
    request_id = getattr(request, "request_id", None) or get_request_id()
    if request_id:
        context["request_id"] = request_id
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False) and user.pk is not None:
        context["user_id"] = user.pk
    org_id = get_current_tenant_id()
    if org_id is not None:
        context["org_id"] = org_id
    match = getattr(request, "resolver_match", None)
    if match is None:
        try:
            match = resolve(
                request.path_info, urlconf=getattr(request, "urlconf", None)
            )
        except Resolver404:
            match = None
    route = getattr(match, "route", None) or getattr(match, "view_name", None)
    if route:
        context["route"] = route
    return context


class RequestLoggingContextMiddleware:
    sync_capable = True
    async_capable = True

    def __init__(self, get_response):
        self.get_response = get_response
        self._is_async = iscoroutinefunction(get_response)
        if self._is_async:
            markcoroutinefunction(self)

    def __call__(self, request):
        if self._is_async:
            return self.__acall__(request)

        token = _REQUEST_LOG_CONTEXT.set(_context_for_request(request))
        try:
            return self.get_response(request)
        finally:
            _REQUEST_LOG_CONTEXT.reset(token)

    async def __acall__(self, request):
        token = _REQUEST_LOG_CONTEXT.set(_context_for_request(request))
        try:
            return await self.get_response(request)
        finally:
            _REQUEST_LOG_CONTEXT.reset(token)
