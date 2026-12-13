from django.contrib import admin

from .models import AuditLog, Case, Document, Entity, Feedback, Link, Mention, Transaction

admin.site.site_header = "FORENSIA administration"


@admin.register(Case)
class CaseAdmin(admin.ModelAdmin):
    list_display = ("name", "reference", "owner", "created")
    filter_horizontal = ("members",)


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("filename", "case", "kind", "bank", "account_no", "status", "uploaded")
    list_filter = ("kind", "status")


@admin.register(Entity)
class EntityAdmin(admin.ModelAdmin):
    list_display = ("name", "case", "kind", "has_statement", "needs_review")
    list_filter = ("kind", "case")
    search_fields = ("name",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("at", "user", "case", "action", "detail")
    list_filter = ("action",)

    def has_change_permission(self, *a):
        return False

    def has_delete_permission(self, *a):
        return False


admin.site.register(Transaction)
admin.site.register(Mention)


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ("created", "user", "role", "years_experience", "sus_score", "usefulness", "trust", "court_ready", "vs_current")


admin.site.register(Link)
