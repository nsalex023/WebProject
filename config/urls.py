from django.contrib import admin
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from accounts.views import ChangePassword, profile
from bookings.calendar import schedule_calendar
from bookings.views import action, mine
from catalog.inventory import download, inventory, picture, qr
from catalog.views import catalog, detail
from circulation.views import desk, statistics

urlpatterns = [
    path("profile/", profile, name="profile"),
    path("profile/password/", ChangePassword.as_view(), name="password_change"),
    path("", catalog, name="catalog"),
    path("books/", catalog, {"kind": "book"}, name="book"),
    path("equipment/", catalog, {"kind": "equipment"}, name="equipment"),
    path("resources/<int:pk>/", detail, name="detail"),
    path("items/<int:item_id>/", detail, name="item"),
    path("resources/<int:pk>/calendar/", schedule_calendar, name="calendar"),
    path("resources/<int:pk>/photo/", picture, name="picture"),
    path("desk/statistics/", statistics, name="statistics"),
    path("inventory/", inventory, name="inventory"),
    path("inventory/download/", download, name="download"),
    path("inventory/qr/<int:pk>/", qr, name="qr"),
    path("mine/", mine, name="mine"),
    path("desk/", desk, name="desk"),
    path("actions/<str:operation>/<int:pk>/", action, name="action"),
    path("admin/", admin.site.urls),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
