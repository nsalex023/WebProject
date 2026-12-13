from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from bookings.views import action, mine
from catalog.views import catalog, detail
from circulation.views import desk

urlpatterns = [
    path("", catalog, name="catalog"),
    path("books/", catalog, {"kind": "book"}, name="book"),
    path("equipment/", catalog, {"kind": "equipment"}, name="equipment"),
    path("resources/<int:pk>/", detail, name="detail"),
    path("mine/", mine, name="mine"),
    path("desk/", desk, name="desk"),
    path("actions/<str:operation>/<int:pk>/", action, name="action"),
    path("admin/", admin.site.urls),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
