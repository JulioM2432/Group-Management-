from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch, Q, Count
from django.contrib.auth import login

from .forms import (
    ProjectForm,
    ProjectEditForm,
    ProjectContributorsForm,
    TaskForm,
    GroupForm,
    InviteMembersForm,
)
from .models import Project, Task, Profile, Group
from .forms import CustomUserCreationForm
from django.utils import timezone
import calendar as py_calendar
from datetime import date, timedelta
from django.http import JsonResponse
from django.views.decorators.http import require_POST


@login_required
def home(request):
    now = timezone.now()
    projects = user_projects(request.user)

    closest_projects = (
        projects.filter(completed=False, due_date__gte=now)
        .select_related("owner")
        .prefetch_related(
            "contributors",
            Prefetch("tasks", queryset=Task.objects.order_by("due_date")),
        )
        .order_by("due_date")[:5]
    )
    closest_tasks = (
        Task.objects.filter(project__in=projects, completed=False, due_date__gte=now)
        .select_related("project__group")
        .order_by("due_date")[:10]
    )
    # gets all the tasks assigned to the user who is currently logged in
    assigned_tasks = (
        Task.objects.filter(assignees=request.user)
        .select_related("project")
        .order_by("due_date")
    )
    # gets today's date
    today = timezone.localdate()
    # reads the requested year and month from the URL, but the calendar will default to the current month
    try:
        year = int(request.GET.get("year", today.year))
        month = int(request.GET.get("month", today.month))
        # checks if the month is valid
        if month < 1 or month > 12:
            raise ValueError
        selected_month = date(year, month, 1)
    # if the URL has invalid date values, return to the current month
    except ValueError:
        selected_month = today.replace(day=1)

    tasks_by_date = {}

    for task in assigned_tasks:
        task_date = timezone.localtime(task.due_date).date()

        if task_date not in tasks_by_date:
            tasks_by_date[task_date] = []

        tasks_by_date[task_date].append(task)

    projects_by_date = {}

    for project in projects:
        project_date = timezone.localtime(project.due_date).date()

        if project_date not in projects_by_date:
            projects_by_date[project_date] = []

        projects_by_date[project_date].append(project)
    # generates the calendar grids of the selected month
    # 7 days for each week and also includes days from neighboring months
    calendar_weeks = []

    for week_dates in py_calendar.Calendar(firstweekday=0).monthdatescalendar(
        selected_month.year, selected_month.month
    ):
        week = []

        for day in week_dates:
            week.append({
                "date": day,
                "in_month": day.month == selected_month.month,
                "tasks": tasks_by_date.get(day, []),
                "projects": projects_by_date.get(day, []),
            })
        
        calendar_weeks.append(week)
    # calculate the previous and next months for the calendar navigation links.
    previous_month = (selected_month - timedelta(days=1)).replace(day=1)
    next_month = (selected_month + timedelta(days=32)).replace(day=1)

    user_groups = (
        Group.objects.filter(Q(owner=request.user) | Q(members=request.user))
        .select_related("owner")
        .prefetch_related("members")
        .distinct()
        .order_by("name")
    )

    return render(request, "home/home.html", {
        "user_groups": user_groups,
        "closest_projects": closest_projects,
        "closest_tasks": closest_tasks,
        "assigned_tasks": assigned_tasks,
        "calendar_weeks": calendar_weeks,
        "selected_month": selected_month,
        "previous_month": previous_month,
        "next_month": next_month,
    })

@login_required
@require_POST
def create_group(request):
    form = GroupForm(request.POST)
    if form.is_valid():
        group = form.create(owner=request.user)
        return JsonResponse({"ok": True, "id": group.pk})
    return JsonResponse(
        {"ok": False, "errors": {field: list(errs) for field, errs in form.errors.items()}},
        status=400,
    )

def dashboard(request):
    if request.user.is_authenticated:
        return redirect("home")
    return render(request, "registration/dashboard.html")

def sign_up(request):
    if request.method == "POST":
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("home")
    else:
        form = CustomUserCreationForm()

    return render(request, 'registration/sign_up.html', {'form': form})


def user_projects(user):
    return Project.objects.filter(
        Q(owner=user)
        | Q(contributors=user)
        | Q(group__owner=user)
        | Q(group__members=user)
    ).distinct()


@login_required
def add_project(request):
    form = ProjectForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        project = form.save(commit=False)
        project.owner = request.user
        project.save()
        # A group acts as a template: its members seed the contributor list once,
        # then the project's contributors are edited independently of the group.
        if project.group_id:
            project.contributors.add(
                *project.group.members.exclude(pk=request.user.pk)
            )
        return redirect("project_view", project_id=project.pk)
    return render(request, "project/add_project.html", {"form": form})


@login_required
def projects(request):
    projects = (
        user_projects(request.user)
        .select_related("owner", "group")
        .annotate(
            total_tasks=Count("tasks", distinct=True),
            done_tasks=Count("tasks", filter=Q(tasks__completed=True), distinct=True),
            contributor_count=Count("contributors", distinct=True),
        )
        .order_by("completed", "due_date")
    )
    return render(request, "project/project_list.html", {
        "projects": projects,
        "now": timezone.now(),
    })


@login_required
def project_view(request, project_id):
    project = get_object_or_404(
        user_projects(request.user).select_related("owner", "group"),
        pk=project_id,
    )
    tasks = project.tasks.prefetch_related("assignees").order_by("due_date")

    return render(request, "project/view_project.html", {
        "project": project,
        "tasks": tasks,
        "contributors": project.contributors.all(),
        "open_tasks": tasks.filter(completed=False).count(),
        "done_count": tasks.filter(completed=True).count(),
        "now": timezone.now(),
        # Rendered inside the add/edit dialogs so the widgets (and the
        # project-scoped assignee list) come from the forms, not hand-written markup.
        "task_form": TaskForm(project=project),
        "project_form": ProjectEditForm(instance=project, user=request.user),
    })


def _project_for(user, project_id):
    """Resolve a project through user_projects() so non-members get a 404."""
    return get_object_or_404(user_projects(user), pk=project_id)


def _task_for(user, task_id):
    """Resolve a task through its project's access scope."""
    return get_object_or_404(
        Task.objects.filter(project__in=user_projects(user)).select_related("project"),
        pk=task_id,
    )


def _form_errors(form, status=400):
    return JsonResponse(
        {"ok": False, "errors": {f: list(e) for f, e in form.errors.items()}},
        status=status,
    )


@login_required
@require_POST
def edit_project(request, project_id):
    project = _project_for(request.user, project_id)
    form = ProjectEditForm(request.POST, instance=project, user=request.user)
    if form.is_valid():
        form.save()
        return JsonResponse({"ok": True})
    return _form_errors(form)


@login_required
@require_POST
def add_contributors(request, project_id):
    project = _project_for(request.user, project_id)
    form = ProjectContributorsForm(request.POST)
    if form.is_valid():
        users = form.cleaned_data["contributor_emails"]
        project.contributors.add(*users)
        return JsonResponse({"ok": True, "added": len(users)})
    return _form_errors(form)


@login_required
@require_POST
def remove_contributor(request, project_id):
    project = _project_for(request.user, project_id)
    user = get_object_or_404(project.contributors, pk=request.POST.get("user_id"))
    project.contributors.remove(user)
    return JsonResponse({"ok": True})


@login_required
@require_POST
def resync_group_members(request, project_id):
    project = _project_for(request.user, project_id)
    if not project.group_id:
        return JsonResponse(
            {"ok": False, "errors": {"__all__": ["This project has no group."]}},
            status=400,
        )
    before = set(project.contributors.values_list("pk", flat=True))
    members = project.group.members.exclude(pk=project.owner_id)
    project.contributors.add(*members)
    added = len(set(members.values_list("pk", flat=True)) - before)
    return JsonResponse({"ok": True, "added": added})


@login_required
@require_POST
def create_task(request, project_id):
    project = _project_for(request.user, project_id)
    form = TaskForm(request.POST, project=project)
    if form.is_valid():
        task = form.save(commit=False)
        task.project = project
        task.save()
        form.save_m2m()  # Saves assignees (ManyToManyField)
        return JsonResponse({"ok": True, "id": task.pk})
    return _form_errors(form)


@login_required
@require_POST
def edit_task(request, task_id):
    task = _task_for(request.user, task_id)
    form = TaskForm(request.POST, instance=task, project=task.project)
    if form.is_valid():
        form.save()
        return JsonResponse({"ok": True})
    return _form_errors(form)


@login_required
@require_POST
def toggle_task(request, task_id):
    task = _task_for(request.user, task_id)
    task.completed = not task.completed
    task.save(update_fields=["completed"])
    return JsonResponse({"ok": True, "completed": task.completed})


@login_required
@require_POST
def delete_task(request, task_id):
    task = _task_for(request.user, task_id)
    task.delete()
    return JsonResponse({"ok": True})

@login_required
def add_task(request, project_id):
    project = get_object_or_404(user_projects(request.user), pk=project_id)

    form = TaskForm(request.POST or None, project=project)
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        task.project = project
        task.save()
        form.save_m2m() # Saves Assigneees (ManyToManyField)
        return redirect("project_view", project_id=project.pk)
    return render(request, "project/tasks/add_task.html", {"form": form, "project": project})

@login_required
def group_detail(request, group_id):
    groups = Group.objects.filter(Q(owner=request.user) | Q(members=request.user)).distinct()
    group = get_object_or_404(groups, pk=group_id)

    group_projects = group.projects.annotate(
        total_tasks=Count("tasks", distinct=True),
        done_tasks=Count("tasks", filter=Q(tasks__completed=True), distinct=True),
    ).order_by("due_date")

    group_tasks = (
        Task.objects.filter(project__group=group)
        .select_related("project")
        .order_by("due_date")
    )

    return render(request, "group/group_detail.html", {
        "group": group,
        "projects": group_projects,
        "tasks": group_tasks,
        "open_tasks": group_tasks.filter(completed=False).count(),
        "done_count": group_tasks.filter(completed=True).count(),
        "now": timezone.now(),
    })


@login_required
@require_POST
def invite_members(request, group_id):
    groups = Group.objects.filter(Q(owner=request.user) | Q(members=request.user)).distinct()
    group = get_object_or_404(groups, pk=group_id)

    form = InviteMembersForm(request.POST)
    if form.is_valid():
        users = form.cleaned_data["invite_emails"]
        group.members.add(*users)
        return JsonResponse({"ok": True, "added": len(users)})
    return JsonResponse(
        {"ok": False, "errors": {field: list(errs) for field, errs in form.errors.items()}},
        status=400,
    )

