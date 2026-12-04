"""URLconf for the test suite: the package's URLs, so the checks resolve them."""

from django.urls import include, path

urlpatterns = [
    path("payments/", include("codenerix_payments.urls")),
]
