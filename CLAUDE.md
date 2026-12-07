# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

GProj — a Django group-management app for student collaboration on group
projects. CSCI-3340 team project, 3 contributors. Django 6.0.8, Python 3.13,
SQLite, server-rendered templates with Bootstrap via CDN. No JS build; mostly
server-rendered, but group creation and member invites are `fetch()` calls to
three JSON endpoints.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full design.

## Commands

Dependencies come from a **Nix dev shell**, not pip — there is no
`requirements.txt` or virtualenv. direnv enters it automatically; if
`import django` fails, the shell isn't active (`direnv allow`, or `nix develop`).

`manage.py` lives inside `group_management_app/`, but commands are run from the
repo root with that prefix (matching the `Makefile`):

```bash
make run                                                  # runserver on :8000
python group_management_app/manage.py migrate
python group_management_app/manage.py makemigrations
python group_management_app/manage.py createsuperuser
python group_management_app/manage.py check
```

## Directory layout warning

Three similarly named directories — check which one you're editing:

- `group_management_app/` — outer Django **project** dir, holds `manage.py`
- `group_management_app/group_management_app/` — **settings** package
  (`settings.py`, root `urls.py`, `wsgi.py`)
- `group_management_app/groupManagementApp/` — the **app**, camelCase; all
  models, views, forms, and templates live here

**There are two `urls.py` files.** New routes go in the app one
(`groupManagementApp/urls.py`); the root one only mounts the app, `/admin/`,
and DRF's `/api-auth/`.

## Conventions

- **Scope project lookups through `user_projects()`.** In `views.py`, resolve a
  project with `get_object_or_404(user_projects(request.user), pk=project_id)` —
  never `Project.objects.get(pk=...)` followed by an ownership `if`. Filtering
  the queryset is what makes non-members get a 404 and keeps the check
  impossible to forget. Reuse this helper in every new project-scoped view.
  It now matches four ways: project owner, contributor, **group owner, or group
  member** — adding someone to a group grants them every project in it.
- **Group-scoped views repeat the same pattern inline.** `group_detail` and
  `invite_members` each build
  `Group.objects.filter(Q(owner=user) | Q(members=user)).distinct()` and
  `get_object_or_404` through it. There is no `user_groups()` helper yet —
  if you add a third group view, extract one rather than copying it again.
- **Always pass `project=` to `TaskForm`.** It narrows the `assignees` queryset
  to project members, which Django enforces at validation time. Omitting it
  silently allows assigning any user.
- **Always pass `user=` to `ProjectForm`.** Same footgun, newer: it narrows the
  `group` choices to the user's own groups. Omitting it lets a POST attach a
  project to any group in the database.
- **Bootstrap classes belong in form `Meta.widgets`**, not hardcoded in
  templates — that's why templates can loop generically over fields. This holds
  for `ProjectForm` and `TaskForm`; the `registration/` forms are the exception
  (hand-written markup, styled by CSS in `base_users.html`).
- **There are two base templates — pick the right one.** App pages extend
  `home/base.html`; auth pages (login, sign-up, password reset) extend
  `registration/base_users.html`. They share no CSS and look like different
  products. Fill `{% block content %}` in either. Forms loop
  `{% for field in form %}` and must include `{% csrf_token %}`.
- **A new page = URL name + view + template.** Link to it with
  `{% url 'name' %}`, never a hardcoded path.
- After editing `models.py`, run `makemigrations` and **commit the migration**.

## Version control

- **Never commit:** `db.sqlite3`, `__pycache__/`, `*.pyc` — all gitignored.
  Each contributor builds their own database with `migrate`.
  Two `.pyc` files under `migrations/__pycache__/` **are** tracked anyway — they
  were committed before the ignore rule. Check `git ls-files`, not `.gitignore`.
- **Do commit:** migrations, so all three contributors share one schema history.
- Don't change `DEBUG`, `SECRET_KEY`, or the Nix flake pins unless asked.

## Testing and verification

```bash
python group_management_app/manage.py test groupManagementApp
```

**`tests.py` is still the empty stub — there are zero tests.** The command
above reports `NO TESTS RAN`. Project access control and the task-assignee
restriction are real in the code but entirely unverified, so **verify changes by
exercising pages in the browser**, and treat a green test run as meaningless.

**Authentication works.** `django.contrib.auth.urls` is mounted at `/accounts/`,
so sign up at `/sign_up/` or log in at `/accounts/login/` — no need for the old
`/admin/`-session workaround. `LOGIN_URL`/`LOGIN_REDIRECT_URL`/
`LOGOUT_REDIRECT_URL` are set, and `@login_required` (on eight views) redirects
correctly.

`/admin/` is still the **only** way to add project contributors or mark a
project or task completed — no view or form writes either one. Group membership
is the exception: `/groups/<id>/invite/` adds members, and **any member can
invite, not just the owner**.

Entry points: `/` renders a public landing page and redirects authenticated
users to `/home/`, which is the dashboard with the calendar.

## Known rough edges

Don't mistake these for things to fix in passing, but don't be confused by them:

- **`settings.MAILERS` is not a Django setting.** It looks like a console email
  backend but does nothing; `EMAIL_BACKEND` is unset, so password-reset mail
  tries real SMTP and fails in dev. Set `EMAIL_BACKEND` if you need reset links.
- **allauth is installed but unwired** — in `INSTALLED_APPS` and `MIDDLEWARE`
  with `SITE_ID`, but no URLs included, no auth backend registered, and its
  migrations unapplied. All auth goes through `django.contrib.auth`.
- **DRF is vestigial.** `rest_framework` and `/api-auth/` are left over from a
  deleted `proj_calendar` API app. The three JSON endpoints are plain Django
  views returning `JsonResponse` — DRF is not involved.
- **`password_reset*` routes are defined twice** — explicitly in the app
  `urls.py` (styled) and again via the `/accounts/` include (unstyled).
- Stale untracked `group_management_app/proj_calendar/` dirs hold only `.pyc`
  files from that deleted app; safe to delete.
- **`Profile` is a stub model with no user link** — only a `bio` field, no FK to
  `User`, no view, no URL. `templates/profile/` is dead code, and
  `profile.html` extends `'base_profile.html'` by an unqualified path that
  would not resolve. Ignore both until someone wires profiles up.
- **Migrations `0002` and `0003` may be unapplied in your local DB.** They add
  `Group`, `Profile`, and `Project.group`. Run `migrate` if group pages raise
  `no such table`.
- "Settings" is still a dead `href="#"` nav link.
