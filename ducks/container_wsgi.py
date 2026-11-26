from django.conf import settings
from whitenoise import WhiteNoise

from .wsgi import application as django_application

application = WhiteNoise(django_application, root=settings.STATIC_ROOT, prefix=settings.STATIC_URL)
