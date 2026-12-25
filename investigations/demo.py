"""Public read-only demonstration (DEMO_READONLY=1).

Every visitor sees the cases of the user "demo" without signing in. Nothing can be uploaded, changed or deleted: the
check is made here, on the server, for every request, and not only by hiding buttons. Run it with its own database
that holds only the synthetic case; never switch it on where real case data are kept."""
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import MiddlewareNotUsed
from django.http import HttpResponse
from django.shortcuts import redirect

from .i18n import lang_of

USERNAME = "demo"
EXPORTS = ("pdf", "docx", "xlsx", "edges")
MESSAGE = "This is a read-only demonstration. Install FORENSIA on your own computer to upload documents or change a case."


class DemoReadOnly:
    def __init__(self, get_response):
        if not getattr(settings, "DEMO_READONLY", False):
            raise MiddlewareNotUsed
        self.get_response = get_response

    def __call__(self, request):
        response = self.handle(request)
        response["X-Robots-Tag"] = "noindex"
        return response

    def handle(self, request):
        path = request.path_info
        if path.startswith(("/login", "/logout")):
            return redirect("case_list")
        if path.startswith(("/admin", "/evaluation")):
            return HttpResponse("Not available in the demonstration.", status=404, content_type="text/plain")
        # the only POST that changes nothing: re-computing the SHA-256 fingerprints of the exhibits
        verify = request.method == "POST" and path.startswith("/case/") and path.endswith("/evidence/")
        if request.method not in ("GET", "HEAD", "OPTIONS") and not verify:
            return HttpResponse(MESSAGE, status=403, content_type="text/plain")
        request.user = User.objects.get(username=USERNAME)  # for this request only; no session is created
        if "/export/" not in path:
            return self.get_response(request)
        fmt = path.rstrip("/").rsplit("/", 1)[-1]  # building a report is slow, so each version is built once
        if fmt not in EXPORTS:
            return HttpResponse("Unknown format.", status=404, content_type="text/plain")
        law = "ID" if request.GET.get("j") == "ID" else "MY"
        key = f"demo-export:{path.strip('/').replace('/', '-')}:{law}:{lang_of(request)}"
        saved = cache.get(key)
        if saved is None:
            response = self.get_response(request)
            if response.status_code != 200:
                return response
            saved = (response.content, response["Content-Type"], response["Content-Disposition"])
            cache.set(key, saved)
        response = HttpResponse(saved[0], content_type=saved[1])
        response["Content-Disposition"] = saved[2]
        return response
