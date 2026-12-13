from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from investigations import evaluation as ev
from investigations import views as v

urlpatterns = [
    path("admin/", admin.site.urls),
    path("login/", auth_views.LoginView.as_view(template_name="investigations/login.html"), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", v.case_list, name="case_list"),
    path("evaluation/tasks/", ev.tasks, name="eval_tasks"),
    path("evaluation/feedback/", ev.feedback, name="feedback"),
    path("evaluation/export.csv", ev.feedback_export, name="feedback_export"),
    path("case/<int:pk>/", v.case_detail, name="case"),
    path("case/<int:pk>/document/<int:did>/", v.document_detail, name="document"),
    path("case/<int:pk>/entities/", v.entity_list, name="entities"),
    path("case/<int:pk>/graph/", v.graph, name="graph"),
    path("case/<int:pk>/graph.json", v.graph_json, name="graph_json"),
    path("case/<int:pk>/graph/layout/", v.graph_layout, name="graph_layout"),
    path("case/<int:pk>/graph/entity/", v.graph_entity, name="graph_entity_new"),
    path("case/<int:pk>/graph/entity/<int:eid>/", v.graph_entity, name="graph_entity"),
    path("case/<int:pk>/graph/link/", v.graph_link, name="graph_link_new"),
    path("case/<int:pk>/graph/link/<int:lid>/", v.graph_link, name="graph_link"),
    path("case/<int:pk>/findings/", v.findings, name="findings"),
    path("case/<int:pk>/export/<str:fmt>/", v.export, name="export"),
    path("case/<int:pk>/audit/", v.audit_module, name="audit"),
    path("case/<int:pk>/risk/", v.risk, name="risk"),
    path("case/<int:pk>/evidence/", v.evidence, name="evidence"),
    path("case/<int:pk>/legal/", v.legal, name="legal"),
]
