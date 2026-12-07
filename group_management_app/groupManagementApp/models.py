from django.conf import settings
from django.db import models

User = settings.AUTH_USER_MODEL

class Profile(models.Model):
    bio = models.TextField(max_length=500, blank=True)

class Group(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="owned_groups")
    members = models.ManyToManyField(User, related_name="member_groups", blank=True)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

class Project(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name="owned_projects")
    group = models.ForeignKey("Group", null=True, blank=True, on_delete=models.SET_NULL, related_name="projects")
    contributors = models.ManyToManyField(User, related_name="projects", blank=True)

    title = models.CharField(max_length=200)
    description = models.CharField(max_length=1000, blank=True)
    due_date = models.DateTimeField()
    completed = models.BooleanField(default=False)

    def __str__(self):
        return self.title


class Task(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    assignees = models.ManyToManyField(User, related_name="tasks", blank=True)

    title = models.CharField(max_length=200)
    description = models.CharField(max_length=1000, blank=True)
    due_date = models.DateTimeField()
    completed = models.BooleanField(default=False)

    def __str__(self):
        return self.title
