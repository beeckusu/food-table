from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.views import View


@method_decorator([login_required, user_passes_test(lambda user: user.is_staff)], name='dispatch')
class StaffView(View):
    """Base for views only staff may use. Everyone else is redirected to the login page."""
