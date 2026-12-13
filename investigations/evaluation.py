"""Expert evaluation pages: task scenarios and the feedback / SUS questionnaire."""
import csv
import io

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect, render

from .models import Case, Feedback

SUS_ITEMS = [
    "I think that I would like to use this system frequently.",
    "I found the system unnecessarily complex.",
    "I thought the system was easy to use.",
    "I think that I would need the support of a technical person to be able to use this system.",
    "I found the various functions in this system were well integrated.",
    "I thought there was too much inconsistency in this system.",
    "I would imagine that most people would learn to use this system very quickly.",
    "I found the system very cumbersome to use.",
    "I felt very confident using the system.",
    "I needed to learn a lot of things before I could get going with this system.",
]
TASKS = [
    ("upload", "Upload a bank statement (PDF) and check its balance verification status."),
    ("passthrough", "Find the account that forwards almost all incoming money within days (pass-through)."),
    ("smurfing", "Find the split (smurfing) transfers and the recipients involved."),
    ("mule", "Identify the mule account named in more than one police report."),
    ("suspect", "Trace how the person named in the police reports is connected to the mule account holder (calls / phones)."),
    ("related", "Find a related-party transaction and explain the relationship."),
    ("timeline", "Use the Timeline view to describe the order in which money moved."),
    ("map", "Use the Map view to see where the money was withdrawn in cash."),
    ("edit", "Add a relationship or note on the chart and save the layout."),
    ("report", "Download the PDF report and judge whether it could support testimony."),
]
LIKERT = [(1, "Strongly disagree"), (2, "Disagree"), (3, "Neutral"), (4, "Agree"), (5, "Strongly agree")]


@login_required
def tasks(request):
    demo = Case.objects.filter(owner=request.user, reference__startswith="FS-DEMO").first()
    return render(request, "investigations/eval_tasks.html", {"tasks": TASKS, "demo": demo})


@login_required
def feedback(request):
    if request.method == "POST":
        p = request.POST
        if not p.get("consent"):
            messages.error(request, "Please tick the consent box to submit.")
            return redirect("feedback")
        try:
            sus = [int(p[f"sus{i}"]) for i in range(10)]
        except (KeyError, ValueError):
            messages.error(request, "Please answer all ten usability statements.")
            return redirect("feedback")
        num = lambda k: int(p[k]) if p.get(k, "").isdigit() else None
        Feedback.objects.create(user=request.user, consent=True, role=p.get("role", "")[:80],
                                years_experience=num("years"), tools_used=p.get("tools", "")[:200], sus=sus,
                                tasks_done=p.getlist("tasks"), usefulness=num("usefulness"), trust=num("trust"),
                                court_ready=num("court_ready"), vs_current=num("vs_current"),
                                liked=p.get("liked", "")[:4000], improve=p.get("improve", "")[:4000])
        messages.success(request, "Thank you — your evaluation has been recorded.")
        return redirect("case_list")
    return render(request, "investigations/eval_feedback.html", {"items": list(enumerate(SUS_ITEMS)), "tasks": TASKS,
                                                                "likert": LIKERT, "done": Feedback.objects.filter(user=request.user).count()})


@staff_member_required
def feedback_export(request):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["submitted", "user", "role", "years_experience", "tools_used"] + [f"SUS{i + 1}" for i in range(10)] +
               ["SUS_score", "tasks_done", "usefulness", "trust", "court_ready", "vs_current_tools", "liked", "improve"])
    rows = list(Feedback.objects.select_related("user"))
    for f in rows:
        w.writerow([f.created.isoformat(timespec="minutes"), f.user.username, f.role, f.years_experience, f.tools_used] +
                   f.sus + [f.sus_score, ";".join(f.tasks_done), f.usefulness, f.trust, f.court_ready, f.vs_current, f.liked, f.improve])
    scores = [f.sus_score for f in rows if f.sus_score is not None]
    if scores:
        w.writerow([])
        w.writerow(["n", len(scores), "mean SUS", round(sum(scores) / len(scores), 1)])
    resp = HttpResponse(buf.getvalue().encode("utf-8-sig"), content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="forensia_evaluation.csv"'
    return resp
