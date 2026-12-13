from django.conf import settings
from django.db import models


class Case(models.Model):
    name = models.CharField(max_length=200)
    reference = models.CharField("Reference no.", max_length=60, blank=True)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="owned_cases")
    members = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="member_cases")
    # analysis parameters (tunable per case)
    reporting_threshold = models.DecimalField("Cash reporting threshold (RM)", max_digits=14, decimal_places=2, default=25000)
    passthrough_days = models.PositiveSmallIntegerField("Pass-through window (days)", default=3)
    created = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=0)  # bumped on every change; keys the analysis cache

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.name

    def touch(self):
        Case.objects.filter(pk=self.pk).update(version=models.F("version") + 1)
        self.refresh_from_db(fields=["version"])

    def can_access(self, user):
        return user.is_superuser or self.owner_id == user.id or self.members.filter(id=user.id).exists()


class Entity(models.Model):
    KINDS = [("company", "Company"), ("person", "Person"), ("cash", "Cash"), ("phone", "Phone"), ("email", "Email"),
             ("address", "Address"), ("vehicle", "Vehicle"), ("device", "Device"), ("social", "Social media"),
             ("other", "Other")]
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="entities")
    name = models.CharField(max_length=200)
    norm_name = models.CharField(max_length=200, db_index=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="other")
    account_no = models.CharField(max_length=40, blank=True)
    aliases = models.JSONField(default=list, blank=True)
    identifiers = models.JSONField(default=dict, blank=True)  # {"ic": [...], "phone": [...], "account": [...]}
    has_statement = models.BooleanField(default=False)
    needs_review = models.BooleanField(default=False)  # fuzzy name match below review threshold
    note = models.TextField(blank=True)  # analyst annotation
    manual = models.BooleanField(default=False)  # added by hand on the chart
    pos_x = models.FloatField(null=True, blank=True)  # saved chart layout
    pos_y = models.FloatField(null=True, blank=True)
    lat = models.FloatField(null=True, blank=True)
    lon = models.FloatField(null=True, blank=True)
    geo_source = models.CharField(max_length=20, blank=True)  # gazetteer / inherited / analyst
    geo_label = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "entities"

    def __str__(self):
        return self.name

    def add_identifier(self, kind, value):
        if not value:
            return False
        ids = dict(self.identifiers)
        vals = ids.setdefault(kind, [])
        if value in vals:
            return False
        vals.append(value)
        self.identifiers = ids
        return True


class Document(models.Model):
    KINDS = [("statement", "Bank statement"), ("edgelist", "Transfer list"), ("report", "Police report"),
             ("relations", "Relationship list"), ("cdr", "Call records")]
    STATUS = [("ok", "Balance-verified"), ("partial", "Partially verified"), ("failed", "Verification failed"),
              ("na", "Not applicable")]
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=10, choices=KINDS, default="statement")
    file = models.FileField(upload_to="documents/%Y/%m/")
    filename = models.CharField(max_length=255)
    sha256 = models.CharField(max_length=64)
    bank = models.CharField(max_length=80, blank=True)
    holder = models.ForeignKey(Entity, null=True, blank=True, on_delete=models.SET_NULL, related_name="documents")
    account_no = models.CharField(max_length=40, blank=True)
    report_no = models.CharField(max_length=80, blank=True)
    text = models.TextField(blank=True)  # full text of police reports
    date_from = models.DateField(null=True, blank=True)
    date_to = models.DateField(null=True, blank=True)
    opening_balance = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    closing_balance = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=8, choices=STATUS, default="ok")
    rows_verified = models.PositiveIntegerField(default=0)
    rows_failed = models.PositiveIntegerField(default=0)
    log = models.JSONField(default=list, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind", "holder__name", "date_from"]

    def __str__(self):
        return self.filename


class Transaction(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="transactions")
    seq = models.PositiveIntegerField()
    date = models.DateField()
    description = models.TextField()
    debit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    balance = models.DecimalField(max_digits=16, decimal_places=2, null=True, blank=True)
    channel = models.CharField(max_length=30, blank=True)
    raw_counterparty = models.CharField(max_length=200, blank=True)
    counterparty = models.ForeignKey(Entity, null=True, blank=True, on_delete=models.SET_NULL, related_name="counter_txns")
    # transfer lists & police reports state sender/receiver explicitly
    sender = models.ForeignKey(Entity, null=True, blank=True, on_delete=models.SET_NULL, related_name="sent_txns")
    receiver = models.ForeignKey(Entity, null=True, blank=True, on_delete=models.SET_NULL, related_name="received_txns")
    data_score = models.FloatField(default=1.0)      # 1 = verified by running balance
    identity_score = models.FloatField(default=1.0)  # confidence of counterparty match
    page = models.PositiveSmallIntegerField(default=1)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["document", "seq"]

    @property
    def mu(self):
        """Fuzzy membership of the edge = data confidence x identity confidence (product t-norm)."""
        return round(self.data_score * self.identity_score, 3)

    @property
    def amount(self):
        return self.debit or self.credit


class Link(models.Model):
    """Non-financial relationship (ownership, family, shared address/phone, calls...)."""
    KINDS = [("director", "Director of"), ("shareholder", "Shareholder of"), ("owner", "Owner of"),
             ("employee", "Employee of"), ("spouse", "Spouse of"), ("family", "Family of"), ("associate", "Associate of"),
             ("uses_phone", "Uses phone"), ("uses_email", "Uses email"), ("address", "Registered / lives at"),
             ("call", "Called"), ("message", "Messaged"), ("owns_vehicle", "Owns vehicle"), ("uses_device", "Uses device"),
             ("social", "Social media account"), ("other", "Other")]
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="links")
    source = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="links_out")
    target = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="links_in")
    kind = models.CharField(max_length=14, choices=KINDS, default="other")
    label = models.CharField(max_length=80, blank=True)  # e.g. "shareholder 70%"
    date = models.DateField(null=True, blank=True)
    count = models.PositiveIntegerField(default=1)  # e.g. number of calls
    duration_s = models.PositiveIntegerField(default=0)
    events = models.JSONField(default=list, blank=True)  # ISO timestamps of individual calls/messages (CDR)
    mu = models.FloatField(default=0.9)  # confidence: Verified 0.95 / Corroborated 0.8 / Unverified 0.5
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.CASCADE, related_name="links")
    note = models.CharField(max_length=300, blank=True)
    manual = models.BooleanField(default=False)
    auto = models.BooleanField(default=False)  # derived by FORENSIA (e.g. identifier -> phone entity)

    class Meta:
        ordering = ["kind"]

    def __str__(self):
        return f"{self.source} —{self.get_kind_display()}→ {self.target}"


class Mention(models.Model):
    """An entity named in a police report (complainant, recipient of funds, suspect)."""
    ROLES = [("complainant", "Complainant"), ("recipient", "Recipient of funds"), ("suspect", "Suspect")]
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="mentions")
    entity = models.ForeignKey(Entity, on_delete=models.CASCADE, related_name="mentions")
    role = models.CharField(max_length=12, choices=ROLES)
    excerpt = models.CharField(max_length=300, blank=True)


class AuditLog(models.Model):
    at = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    case = models.ForeignKey(Case, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=60)
    detail = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-at"]


class Feedback(models.Model):
    """Expert evaluation: System Usability Scale (Brooke, 1996) + task completion + comparison with current tools."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feedback")
    created = models.DateTimeField(auto_now_add=True)
    consent = models.BooleanField(default=False)
    role = models.CharField(max_length=80, blank=True)
    years_experience = models.PositiveSmallIntegerField(null=True, blank=True)
    tools_used = models.CharField(max_length=200, blank=True)
    sus = models.JSONField(default=list)  # ten answers 1..5
    tasks_done = models.JSONField(default=list)
    usefulness = models.PositiveSmallIntegerField(null=True, blank=True)  # 1..5
    trust = models.PositiveSmallIntegerField(null=True, blank=True)
    court_ready = models.PositiveSmallIntegerField(null=True, blank=True)
    vs_current = models.PositiveSmallIntegerField(null=True, blank=True)
    liked = models.TextField(blank=True)
    improve = models.TextField(blank=True)

    class Meta:
        ordering = ["-created"]

    @property
    def sus_score(self):
        if len(self.sus) != 10:
            return None
        odd = sum(int(self.sus[i]) - 1 for i in range(0, 10, 2))
        even = sum(5 - int(self.sus[i]) for i in range(1, 10, 2))
        return (odd + even) * 2.5
