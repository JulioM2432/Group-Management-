# GProj — Architecture

Technical reference for the GProj codebase. For the project pitch and run
instructions see [README.md](README.md); for sprint goals see
[PLANNING.md](PLANNING.md).

## Overview

GProj is a group-management web app for student collaboration on group projects.
It is a conventional server-rendered Django application:

| | |
|---|---|
| Framework | Django 6.0.8 |
| Language | Python 3.13 |
| Database | SQLite (local file) |
| Frontend | Django templates + Bootstrap 6 alpha via CDN |
| Auth | `django.contrib.auth` (default `User` model), email-as-username |

There is **no** JavaScript build step and no asset pipeline. Nearly every page is
a full server-rendered HTML response — including the homepage calendar, which is
computed in Python. Adding a feature means adding a URL, a view, and a template.

The one exception is group management: creating a group and inviting members are
`fetch()` POSTs to three views that return `JsonResponse` rather than HTML. These
are hand-written Django views, **not** DRF endpoints.

Two third-party packages are installed but **not actually in use**:
`django-allauth` (in `INSTALLED_APPS` and `MIDDLEWARE`, but no URLs mounted and
no auth backend registered) and `djangorestframework` (left over from a deleted
calendar API app). See [Known issues](#known-issues-and-gotchas).

## Repository layout

```
Group-Management/
├── ARCHITECTURE.md CLAUDE.md README.md PLANNING.md
├── Makefile                      # `make run` → runserver
├── flake.nix / flake.lock        # Nix dev shell: python3 + django_6 + allauth + DRF
├── .envrc                        # `use flake` (gitignored — see gotchas)
└── group_management_app/         # ① Django PROJECT dir — holds manage.py
    ├── manage.py
    ├── db.sqlite3                # local only, gitignored
    ├── group_management_app/     # ② settings PACKAGE
    │   ├── settings.py
    │   ├── urls.py               #    root URLconf
    │   ├── wsgi.py / asgi.py
    │   └── __init__.py
    └── groupManagementApp/       # ③ the single Django APP — all features live here
        ├── models.py             #    Group, Project, Task, Profile (stub)
        ├── views.py              #    10 views + the user_projects() helper
        ├── forms.py              #    7 forms (3 model, 1 plain, 3 auth-related)
        ├── urls.py               #    app URLconf
        ├── admin.py              #    registers Group + Project + Task (bare)
        ├── tests.py              #    EMPTY STUB — zero tests
        ├── migrations/           #    0001_initial, 0002_profile_group, 0003_project_group
        └── templates/
            ├── home/
            │   ├── base.html     #    app layout + the create-group modal
            │   └── home.html     #    dashboard: calendar, groups, deadlines
            ├── group/
            │   └── group_detail.html
            ├── project/
            │   ├── project_list.html
            │   ├── add_project.html
            │   ├── view_project.html
            │   └── tasks/add_task.html
            ├── profile/          #    DEAD — no view or URL reaches these
            │   ├── base_profile.html
            │   └── profile.html
            └── registration/     #    second, independent visual system
                ├── base_users.html
                ├── dashboard.html   login.html   _logout.html   sign_up.html
                └── password_reset_{form,done,confirm,complete}.html
```

A stale, untracked `group_management_app/proj_calendar/` remains on disk holding
only `.pyc` files from a deleted app; it is safe to remove.

## Data model

Both models live in `groupManagementApp/models.py`. The app uses Django's default
user model, but refers to it indirectly via `settings.AUTH_USER_MODEL`, so
swapping in a custom user model later remains possible.

```mermaid
erDiagram
    USER ||--o{ GROUP : owns
    USER }o--o{ GROUP : member_of
    GROUP ||--o{ PROJECT : groups
    USER ||--o{ PROJECT : owns
    USER }o--o{ PROJECT : contributes_to
    PROJECT ||--o{ TASK : contains
    USER }o--o{ TASK : assigned_to

    GROUP {
        string name
        string description
        datetime created_at
    }
    PROJECT {
        string title
        string description
        datetime due_date
        bool completed
    }
    TASK {
        string title
        string description
        datetime due_date
        bool completed
    }
```

**`Group`** — `owner` (FK → User, `related_name="owned_groups"`, CASCADE),
`members` (M2M → User, `related_name="member_groups"`, blank), plus `name`,
`description`, and `created_at` (`auto_now_add`). `__str__` returns `name`.
The creating user is added to `members` as well as being `owner`.

**`Project`** — `owner` (FK → User, `related_name="owned_projects"`, CASCADE),
`group` (FK → Group, **nullable, `SET_NULL`**, `related_name="projects"`),
`contributors` (M2M → User, `related_name="projects"`, blank), plus `title`,
`description`, `due_date`, `completed`. `__str__` returns `title`.

**`Profile`** — a stub: a single `bio` `TextField` and **no link to `User`**. No
view, URL, or form touches it. Dead weight until someone finishes it.

**`Task`** — `project` (FK → Project, `related_name="tasks"`, CASCADE),
`assignees` (M2M → User, `related_name="tasks"`, blank), plus the same four
scalar fields. **No `__str__`**, so the admin lists tasks as "Task object (1)".

Consequences worth knowing:

- A user reaches a project **four** ways: owning it, being a contributor, owning
  its group, or being a member of its group. There is no single membership
  table, which is why the authorization helper below is a four-clause
  `Q(...) | Q(...)` query. Adding someone to a group silently grants them every
  project in that group.
- Deleting a user cascades away the projects **and groups** they own, including
  other people's tasks inside them. Known and deliberately deferred.
- `Project.group` is `SET_NULL`, not CASCADE — deleting a group orphans its
  projects rather than destroying them, but those projects then become visible
  only to their owner and contributors.
- `due_date` is required on both models; `completed` defaults to `False` and is
  deliberately excluded from both forms.
- `description` is a `CharField(max_length=1000, blank=True)`, not a
  `TextField`, so the form renders a single-line input.
- **Neither model defines `Meta.ordering`**, so row order is database-dependent
  anywhere an explicit `.order_by()` is missing (the `projects` list view and
  `project.tasks.all` in the detail template).

## URL map and request flow

The root URLconf (`group_management_app/urls.py`) mounts the admin at `admin/`,
DRF's browsable-API login at `api-auth/`, and the app at `''`. All application
routes come from `groupManagementApp/urls.py`:

| URL | View | Template | Login required |
|---|---|---|---|
| `/` | `dashboard` | `registration/dashboard.html` | no |
| `accounts/` | `django.contrib.auth.urls` (include) | `registration/*` | no |
| `home/` | `home` | `home/home.html` | **yes** |
| `sign_up/` | `sign_up` | `registration/sign_up.html` | no |
| `createGroup/` | `create_group` | — **JSON**, `@require_POST` | yes |
| `groups/<int:group_id>/` | `group_detail` | `group/group_detail.html` | yes |
| `groups/<int:group_id>/invite/` | `invite_members` | — **JSON**, `@require_POST` | yes |
| `projects/` | `projects` | `project/project_list.html` | yes |
| `projects/add_project` | `add_project` | `project/add_project.html` | yes |
| `projects/<int:project_id>` | `project_view` | `project/view_project.html` | yes |
| `projects/<int:project_id>/add_task` | `add_task` | `project/tasks/add_task.html` | yes |
| `password_reset/` | `PasswordResetView` | `registration/password_reset_form.html` | no |
| `password_reset/done/` | `PasswordResetDoneView` | `..._done.html` | no |
| `reset/<uidb64>/<token>/` | `PasswordResetConfirmView` | `..._confirm.html` | no |
| `reset/done/` | `PasswordResetCompleteView` | `..._complete.html` | no |

`/` is the public landing page; `dashboard` redirects authenticated users
straight to `home`. Eight views carry `@login_required`, and because
`LOGIN_URL = "login"` is set, anonymous requests redirect to
`/accounts/login/?next=…` and that page renders. Templates must always resolve
links through `{% url 'name' %}` rather than hardcoded paths.

`createGroup/` and the invite route are `@require_POST`, so a browser GET
returns **405**. Both answer with `{"ok": true, ...}` on success or
`{"ok": false, "errors": {...}}` with status **400** on validation failure — the
modal JS in `home/base.html` renders those errors inline.

Note the two `projects/` detail routes have **no trailing slash**, which is what
makes the relative link `"{{project.id}}/add_task"` in `view_project.html`
resolve correctly.

The create views follow one shared shape — bind the form to `request.POST or
None`, so a GET renders empty and a POST validates in the same function:

```python
form = ProjectForm(request.POST or None)
if request.method == "POST" and form.is_valid():
    ...
    return redirect("project_view", project_id=project.pk)
return render(request, "...", {"form": form})
```

Both creates redirect to the project detail page on success (POST-redirect-GET).

### The homepage calendar

`views.home` renders a month grid with **no JavaScript and no model** —
it is built from the standard library:

1. The selected month comes from the query string (`?year=&month=`), defaulting
   to `timezone.localdate()`. Invalid or out-of-range values raise `ValueError`
   and fall back to the current month.
2. `calendar.Calendar(firstweekday=0).monthdatescalendar(y, m)` produces
   Monday-first weeks, including neighbouring-month spillover days.
3. Tasks assigned to the user and all of the user's projects are bucketed into
   `dict[date] → list` maps, keyed on `timezone.localtime(due_date).date()`.
4. The context carries `calendar_weeks` (weeks of seven
   `{date, in_month, tasks, projects}` dicts) plus `selected_month`,
   `previous_month`, and `next_month` for the prev/next links.

The same view also computes the "closest" upcoming projects and tasks, using
`select_related`/`prefetch_related` for the project cards, and the user's groups
(owned or joined) for the dashboard's group list.

### Groups

`Group` is the newest feature and the one the app is named for. The flow:

- **Create** — a modal in `home/base.html` POSTs `name`, `description`, and a
  free-text `invite_emails` field to `createGroup/` via `fetch()`. The view
  returns the new group's id as JSON and the page navigates to its detail page.
  The creator becomes both `owner` and a `member`.
- **View** — `group_detail` renders the group's projects annotated with
  `total_tasks` / `done_tasks` counts (via `Count(..., filter=..., distinct=True)`)
  plus flat open/done task counts for the header.
- **Invite** — `invite_members` resolves each submitted address to an existing
  `User` and adds them to `members`. Addresses with no account are rejected.

`Project.group` is optional, so projects still work standalone; `ProjectForm`
offers a "No group" choice as `empty_label`.

## Authorization model

This is the most important design decision in the codebase, and the pattern to
copy for any new project-scoped view.

`views.py` defines a single helper:

```python
def user_projects(user):
    return Project.objects.filter(
        Q(owner=user)
        | Q(contributors=user)
        | Q(group__owner=user)
        | Q(group__members=user)
    ).distinct()
```

Views that take a `project_id` then resolve it **through that queryset**:

```python
project = get_object_or_404(user_projects(request.user), pk=project_id)
```

Scoping the queryset rather than fetching the object and then checking ownership
means a non-member receives a **404, not a 403** — they cannot distinguish "not
mine" from "does not exist", so project IDs can't be probed by enumeration. It
also makes the authorization impossible to forget: there is no code path that
loads a project without filtering it. `.distinct()` is required because the M2M
join can otherwise return duplicate rows.

Group-scoped views apply the same idea, but **inline rather than through a
helper** — both `group_detail` and `invite_members` open with:

```python
groups = Group.objects.filter(Q(owner=request.user) | Q(members=request.user)).distinct()
group = get_object_or_404(groups, pk=group_id)
```

An outsider therefore gets a 404 from a group page, confirmed by request. This
duplication is the obvious candidate for a `user_groups()` helper the moment a
third group view appears.

A second layer guards the task form. `TaskForm.__init__` accepts a `project`
kwarg and narrows the assignee choices to everyone who can reach the project —
its owner, its contributors, and (when it has a group) the group's owner and
members:

```python
ids = {project.owner_id}
ids.update(project.contributors.values_list("pk", flat=True))
if project.group_id:
    ids.add(project.group.owner_id)
    ids.update(project.group.members.values_list("pk", flat=True))
self.fields["assignees"].queryset = User.objects.filter(pk__in=ids)
```

Because Django validates `ModelMultipleChoiceField` against this queryset on
submit, this is real enforcement rather than a UI nicety — a tampered POST naming
an outside user fails validation. **Always pass `project=` when constructing
`TaskForm`**; omitting it silently falls back to all users.

`ProjectForm` now carries the identical hazard one level up: it takes a `user`
kwarg and restricts the `group` dropdown to that user's groups. **Omitting
`user=` leaves every group in the database selectable**, so a crafted POST could
file a project under someone else's group.

One deliberate looseness: `invite_members` scopes by membership, not ownership,
so **any member of a group can add further members** — verified by request. If
invites should be owner-only, that view is the place to tighten.

Every layer here is **entirely untested** — see [Testing](#testing).

## Forms

`groupManagementApp/forms.py` holds five classes:

| Form | Purpose |
|---|---|
| `ProjectForm` | `ModelForm` on `Project` — adds `group`, takes `user=` kwarg |
| `TaskForm` | `ModelForm` on `Task` — adds `assignees`, takes `project=` kwarg |
| `GroupForm` | `ModelForm` on `Group` — `name`, `description`, plus `invite_emails` |
| `InviteMembersForm` | Plain `Form` — just `invite_emails`, for the invite endpoint |
| `CustomUserCreationForm` | Sign-up; email-as-username plus a display name |
| `StyledPasswordResetForm` | Adds a placeholder/autocomplete to the reset email field |
| `StyledSetPasswordForm` | Adds placeholders to the new-password fields |

The project/task `ModelForm`s omit `completed` so it takes its model default, and
both declare their Bootstrap classes and `datetime-local` inputs in
`Meta.widgets` — styling lives in the form, not the template, which is why
templates can loop generically over fields. `TaskForm` additionally renders
`assignees` as checkboxes, labelling each with
`get_full_name() or first_name or username.split("@")[0]` so email-as-username
accounts show a readable name.

`GroupForm` carries the invite logic. `clean_invite_emails` splits the raw field
on commas/whitespace/semicolons, looks each address up against **both** `email`
and `username` case-insensitively, and **raises a validation error listing any
address with no account** — so inviting an unregistered user fails the whole
submission rather than sending an invitation. Its `create(owner=...)` saves the
group and adds the owner plus the resolved users to `members`.

`InviteMembersForm` reuses that method by direct assignment —
`clean_invite_emails = GroupForm.clean_invite_emails` — which works because the
method only touches `self.cleaned_data`. Unusual, but intentional and harmless.

`CustomUserCreationForm` implements email-as-username on the stock `User` model:
`clean_email` lowercases the address and rejects duplicates case-insensitively,
and `save()` copies it into `username` while putting the submitted name in
`first_name`. The `email` field itself is in `Meta.fields`, so `User.email` is
populated too and password reset can find the account. The three auth forms are
styled by hand-written CSS in `base_users.html`, not Bootstrap classes.

`add_task` saves with `commit=False` to attach the parent project, which defers
many-to-many handling, so it must call `form.save_m2m()` afterward or the
selected assignees are silently dropped.

## Templates

`APP_DIRS=True` and `TEMPLATES['DIRS']` is empty, so every template resolves from
`groupManagementApp/templates/`.

**There are two independent base templates**, each with its own `<!doctype html>`
and its own CSS — the authenticated app and the auth pages genuinely look like
two different products:

- **`home/base.html`** — the app layout. Bootstrap 6 alpha via CDN, Google
  Fonts, ~100 lines of inline `<style>` using CSS custom properties, and a real
  navbar with a POST logout form and dropdown menus. Blocks: `tab_title`,
  `extra_head`, `content`.
- **`registration/base_users.html`** — the auth layout. No Bootstrap at all.
  Blocks: `title`, `extra_head`, `body_class`, `body`, `eyebrow`, `heading`,
  `subtitle`, `content`.

`home/home.html` and everything under `project/` extend the first;
everything under `registration/` extends the second.

Form templates share one idiom — iterate fields, render label, widget, and
errors, and include `{% csrf_token %}`:

```django
{% for field in form %}
  <div class="mb-3">
    <label class="form-label">{{ field.label }}:</label>
    {{ field }}
    {% for error in field.errors %}<div class="text-danger">{{ error }}</div>{% endfor %}
  </div>
{% endfor %}
```

The `registration/` pages break this idiom deliberately, hand-writing each field
so the auth CSS can style it.

## Development environment

Dependencies are managed per person, but **Nix** can be used. `flake.nix` pins
nixpkgs to `nixos-26.05` and provides `python3` plus `python313Packages.django_6`,
`django-allauth`, and `djangorestframework`; `.envrc` contains `use flake`, so
direnv enters the shell automatically on `cd`.

```bash
direnv allow                                   # or: nix develop
make run                                       # → runserver on :8000
python group_management_app/manage.py migrate   # build local db.sqlite3
python group_management_app/manage.py createsuperuser
```

All `manage.py` commands are run from the repo root with the
`group_management_app/` prefix, matching the `Makefile`.

`db.sqlite3` is **not** in version control — each contributor builds their own by
running `migrate`. Migrations themselves *are* committed, so everyone shares one
schema history; run `makemigrations` after changing `models.py` and commit the
result. Models and migrations are currently in sync
(`makemigrations --check` reports no changes).

## Testing

`groupManagementApp/tests.py` is **the untouched Django stub — there are zero
tests.** `manage.py test groupManagementApp` reports `NO TESTS RAN`.

This matters because the two authorization layers described above are precisely
the behaviour that most needs regression cover, and they have none. The highest
value tests to write first:

- a non-member gets a 404 from `project_view`, `add_task`, and `group_detail`;
- `user_projects()` returns projects reached all four ways (owner, contributor,
  group owner, group member) without duplicates;
- `TaskForm(project=...)` rejects an assignee who is not a project or group
  member, and accepts a group member;
- `TaskForm` without `project=` and `ProjectForm` without `user=` both fall open
  (pinning the two footguns);
- `createGroup/` rejects an unknown invite email with a 400 and creates nothing.

Until those exist, verify changes by exercising pages in the browser.

## Planned / not yet built

Updated against `PLANNING.md` Sprint 1:

| Feature | Status |
|---|---|
| User authentication / registration | **Done** — login, sign-up, logout, password reset all wired |
| Planner / calendar + due-date views | **Done** — server-rendered month grid on `/home/` |
| Account management menu | Partial — navbar dropdown with logout; "Settings" is a dead link |
| Home / project menu navigation | Done — real custom navbar |
| Groups / teams | **Done** — `Group` model, create-group modal, detail page, email invites |
| User profiles | Started and abandoned — `Profile` model has no user FK; templates unreachable |
| Project board interface (workflow columns) | Not started — detail page is a flat list |
| Notifications | Not started — no working email backend (see gotchas) |
| Task completion toggle | `completed` exists on both models; read by the calendar and group page, but no UI sets it |
| Contributor invite flow | Groups have one (`/groups/<id>/invite/`); `Project.contributors` still `/admin/`-only |
| Labels for tasks and ideas | Not started — no model |

## Known issues and gotchas

- **`MAILERS` in `settings.py` is not a Django setting.** Django reads
  `EMAIL_BACKEND`, which is unset, so the intended console backend is inert and
  password-reset mail attempts real SMTP. Replacing it with
  `EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"` makes reset
  links appear in the runserver log.
- **allauth is installed but unwired.** `allauth`, `allauth.account`,
  `django.contrib.sites`, `SITE_ID`, and `AccountMiddleware` are all configured,
  but no allauth URLs are mounted, `AUTHENTICATION_BACKENDS` is left at the
  default (allauth's backend is not registered), and its migrations are
  unapplied. Either wire it up or drop it — right now it is live middleware
  doing nothing.
- **DRF is vestigial.** `rest_framework` and `path('api-auth/', ...)` survive
  from a `proj_calendar` API app deleted in `40faf5d`. The three JSON endpoints
  are plain Django views using `JsonResponse`; DRF serves nothing.
- **The password-reset routes are defined twice** — explicitly in the app
  URLconf with the styled forms, and again through the `/accounts/` include.
  `/accounts/password_reset/` therefore serves an unstyled duplicate.
- **`dashboard.html` links to `{% url 'password_change' %}`**, but its templates
  were deleted, so that page falls back to Django's unstyled admin-flavoured
  form.
- **`sign_up.html` says "use at least 8 characters"** while
  `MinimumLengthValidator` is configured with `min_length: 12`.
- **`DEBUG = True`, a literal committed `SECRET_KEY`, and an empty
  `ALLOWED_HOSTS`.** Fine for coursework, all three must change before any
  deployment.
- **`.envrc` is gitignored**, so a fresh clone gets no direnv activation even
  though the Nix shell is the only dependency story — new contributors must run
  `nix develop` or write their own `.envrc`.
- **Two `.pyc` files under `migrations/__pycache__/` are tracked in git**
  despite the `__pycache__/` ignore rule; they were committed before it existed.
  Check `git ls-files`, not `.gitignore`. `git rm -r --cached` would resolve it.
- **Migrations `0002_profile_group` and `0003_project_group` are unapplied in at
  least one local database.** `showmigrations` marks them `[ ]`, so group pages
  will raise `no such table` until `migrate` is run. Models and migration files
  themselves are in sync (`makemigrations --check` reports no changes).
- **`Profile` is an abandoned stub.** It has a `bio` and nothing else — no FK to
  `User`, so it cannot be associated with anyone, and no view or URL reaches it.
  `templates/profile/profile.html` compounds this by extending
  `'base_profile.html'` instead of `'profile/base_profile.html'`, a path that
  would not resolve if anything ever rendered it.
- **Group authorization is copy-pasted, not shared.** `group_detail` and
  `invite_members` each inline the membership queryset instead of calling a
  helper, which is exactly the drift risk `user_projects()` was created to
  avoid.
- **Any group member can invite further members**, not just the owner — the
  invite view scopes by membership. Deliberate or not, it is worth a decision.
- **Dead `href="#"` nav link** for "Settings".
- **`view_project.html` contains unused dialog scaffolding** ("Dialog Title",
  "Are You Sure?") and inline JS with doubled braces (`{{ … }}`) — an f-string
  escaping leftover that happens to still parse as JavaScript.
- **`admin.py` registers both models bare**, with no `ModelAdmin`,
  `list_display`, or `filter_horizontal`. Since the admin is the only way to
  manage contributors and completion, it is more painful than it needs to be.
- **Bootstrap is pinned to `6.0.0-alpha.1` from a CDN**, so there is no offline
  development and the alpha may introduce breaking changes.
- **`settings.py` docstrings reference Django 6.1.2** and link the 6.1 docs,
  while the pinned version is 6.0.8.
