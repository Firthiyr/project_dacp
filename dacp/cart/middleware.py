from django.utils.deprecation import MiddlewareMixin
from .models import Cart


class CartMiddleware(MiddlewareMixin):
    def process_request(self, request):
        session_key = request.session.session_key
        if session_key:
            request.cart = Cart.objects.filter(session_key=session_key).first()
        else:
            request.cart = None
        return None
