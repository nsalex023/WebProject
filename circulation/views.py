from django.contrib.auth.decorators import login_required

from bookings.views import history_page


@login_required
def desk(request):
    return history_page(request, desk=True)
