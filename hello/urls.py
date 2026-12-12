from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path("", views.homepage, name="home"),
    path("names/", views.name_list, name="name_list"),
    path("names/<int:name_id>/", views.name_detail, name="name_detail"),
    path("names/suggest/", views.suggest_name, name="suggest_name"),
    path("names/<int:name_id>/delete/", views.name_delete, name="name_delete"),
    path("describe/", views.description_form, name="description_create"),
    path("descriptions/<int:description_id>/edit/", views.description_form, name="description_edit"),
    path("descriptions/<int:description_id>/delete/", views.description_delete, name="description_delete"),
    path("report/", views.report, name="report"),

    # Accounts: Django's built-in login/logout views, plus our own sign-up and profile pages.
    path("accounts/login/", auth_views.LoginView.as_view(template_name="hello/login.html"), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/signup/", views.signup, name="signup"),
    path("accounts/profile/", views.profile, name="profile"),
]
