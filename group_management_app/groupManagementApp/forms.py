from .models import Project, Task, Group
from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q
from django.contrib.auth.forms import UserCreationForm, PasswordResetForm, SetPasswordForm
import re

User = get_user_model()

class StyledPasswordResetForm(PasswordResetForm):
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={"placeholder": "Enter your email", "autocomplete": "email"}),
    )

class StyledSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].widget.attrs["placeholder"] = "Enter a new password"
        self.fields["new_password2"].widget.attrs["placeholder"] = "Re-enter your new password"

# requests email during registration
class CustomUserCreationForm(UserCreationForm):
    name = forms.CharField(
        label="Name",
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Enter your name", "autocomplete": "name"}),
    )
    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(attrs={"placeholder": "Enter your email", "autocomplete": "email"}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Password"
        self.fields["password1"].widget.attrs["placeholder"] = "Enter your password"
        self.fields["password2"].label = "Confirm password"
        self.fields["password2"].widget.attrs["placeholder"] = "Re-enter your password"

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["name"].strip()
        if commit:
            user.save()
        return user

def resolve_emails(raw):
    """Turn a comma/space/semicolon separated string of addresses into users.

    Raises ValidationError naming every address with no matching account, so the
    caller can surface it under the field. Shared by every form that invites
    people by email.
    """
    emails = sorted({e.lower() for e in re.split(r"[,\s;]+", raw or "") if e})
    users, missing = [], []
    for email in emails:
        user = User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).first()
        if user:
            users.append(user)
        else:
            missing.append(email)
    if missing:
        raise forms.ValidationError("No account found for: " + ", ".join(missing))
    return users


class GroupForm(forms.ModelForm):
    invite_emails = forms.CharField(required=False)

    class Meta:
        model = Group
        fields = ["name", "description"]

    def clean_invite_emails(self):
        return resolve_emails(self.cleaned_data.get("invite_emails", ""))

    def create(self, owner):
        group = super().save(commit=False)
        group.owner = owner
        group.save()
        group.members.add(owner, *self.cleaned_data["invite_emails"])
        return group

class InviteMembersForm(forms.Form):
    invite_emails = forms.CharField()

    # reuse the same email lookup GroupForm uses
    clean_invite_emails = GroupForm.clean_invite_emails

class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ["title", "description", "due_date", "group"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
            "due_date": forms.DateTimeInput(
                attrs={"type": "datetime-local", "class": "form-control"},
                format="%Y-%m-%dT%H:%M",
            ),
            "group": forms.Select(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group"].required = False
        self.fields["group"].empty_label = "No group"
        if user is not None:
            self.fields["group"].queryset = Group.objects.filter(
                Q(owner=user) | Q(members=user)
            ).distinct()

class ProjectEditForm(ProjectForm):
    """ProjectForm plus `completed`, for editing an existing project.

    Kept separate so the create form keeps letting `completed` default to False.
    """

    class Meta(ProjectForm.Meta):
        fields = ProjectForm.Meta.fields + ["completed"]
        widgets = {
            **ProjectForm.Meta.widgets,
            "completed": forms.CheckboxInput(),
        }


class ProjectContributorsForm(forms.Form):
    contributor_emails = forms.CharField()

    def clean_contributor_emails(self):
        return resolve_emails(self.cleaned_data.get("contributor_emails", ""))


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ["title", "description", "due_date", "assignees"] # completed defaults to False
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
            "due_date": forms.DateTimeInput(
                attrs={"type": "datetime-local",
                       "class": "form-control"},
                format="%Y-%m-%dT%H:%M",
            ),
            "assignees": forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assignees"].label_from_instance = lambda u: (
            u.get_full_name() or u.first_name or u.username.split("@")[0]
        )
        if project is not None:
            ids = {project.owner_id}
            ids.update(project.contributors.values_list("pk", flat=True))
            if project.group_id:
                ids.add(project.group.owner_id)
                ids.update(project.group.members.values_list("pk", flat=True))
            self.fields["assignees"].queryset = User.objects.filter(pk__in=ids)
