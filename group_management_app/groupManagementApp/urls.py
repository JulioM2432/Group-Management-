from django.urls import path, include
from django.contrib.auth import views as auth_views
from .forms import StyledPasswordResetForm, StyledSetPasswordForm
from . import views

urlpatterns = [
    path('accounts/', include('django.contrib.auth.urls')),
    path('home/', views.home, name='home'),
    path('', views.dashboard, name='dashboard'),
    path('sign_up/', views.sign_up, name='sign_up'),
    path('createGroup/', views.create_group, name='createGroup'),
    path('groups/<int:group_id>/', views.group_detail, name='group_detail'),
    path('groups/<int:group_id>/invite/', views.invite_members, name='invite_members'),
    path('projects/', views.projects, name='projects'),
    path('projects/add_project', views.add_project, name='add_project'),
    path('projects/<int:project_id>', views.project_view, name='project_view'),
    path('projects/<int:project_id>/add_task', views.add_task, name='add_task'),
    # JSON endpoints behind the project-page popups
    path('projects/<int:project_id>/edit/', views.edit_project, name='edit_project'),
    path('projects/<int:project_id>/contributors/add/', views.add_contributors, name='add_contributors'),
    path('projects/<int:project_id>/contributors/remove/', views.remove_contributor, name='remove_contributor'),
    path('projects/<int:project_id>/contributors/resync/', views.resync_group_members, name='resync_group_members'),
    path('projects/<int:project_id>/tasks/create/', views.create_task, name='create_task'),
    path('tasks/<int:task_id>/edit/', views.edit_task, name='edit_task'),
    path('tasks/<int:task_id>/toggle/', views.toggle_task, name='toggle_task'),
    path('tasks/<int:task_id>/delete/', views.delete_task, name='delete_task'),
    #account reset password
    path("password_reset/", auth_views.PasswordResetView.as_view(form_class=StyledPasswordResetForm), name="password_reset"),
    path("password_reset/done/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(form_class=StyledSetPasswordForm), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(),name="password_reset_complete"),
]
