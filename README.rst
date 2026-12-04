=========================
django-codenerix-payments
=========================

|pypi| |ci| |quality| |python| |django| |license| |changelog|

.. |pypi| image:: https://img.shields.io/pypi/v/django-codenerix-payments?color=blue
    :target: https://pypi.org/project/django-codenerix-payments/
    :alt: PyPI
.. |ci| image:: https://github.com/codenerix/django-codenerix-payments/actions/workflows/ci.yml/badge.svg
    :target: https://github.com/codenerix/django-codenerix-payments/actions/workflows/ci.yml
    :alt: CI
.. |quality| image:: https://sonarcloud.io/api/project_badges/measure?project=codenerix_django-codenerix-payments&metric=alert_status
    :target: https://sonarcloud.io/summary/new_code?id=codenerix_django-codenerix-payments
    :alt: Quality Gate
.. |python| image:: https://img.shields.io/pypi/pyversions/django-codenerix-payments
    :target: https://pypi.org/project/django-codenerix-payments/
    :alt: Python versions
.. |django| image:: https://img.shields.io/badge/Django-5.2%20%7C%206.0%20%7C%206.1-092E20?logo=django&logoColor=white
    :target: https://www.djangoproject.com/
    :alt: Django
.. |license| image:: https://img.shields.io/badge/license-Apache%202.0-yellow
    :target: https://opensource.org/license/apache-2.0
    :alt: License: Apache 2.0
.. |changelog| image:: https://img.shields.io/badge/changelog-CHANGELOG-orange.svg
    :target: https://github.com/codenerix/django-codenerix-payments/blob/master/CHANGELOG
    :alt: Changelog

Codenerix Payments is a module that enables `CODENERIX <https://www.codenerix.com/>`_ to manage payments and let clients to pay online.

.. image:: https://github.com/codenerix/django-codenerix/raw/master/codenerix/static/codenerix/img/codenerix.png
    :target: https://www.codenerix.com
    :alt: Try our demo with Codenerix Cloud

********
Features
********

This module support the next providers:

* `Paypal <https://www.paypal.com/>`_
* `Redsys <https://www.redsys.es/en/>`_
* `Yeepay <https://yeepay.com/>`_

****
Demo
****

You can have a look to our demos online:

* `CODENERIX Simple Agenda DEMO <http://demo.codenerix.com>`_.
* `CODENERIX Full ERP DEMO <https://erp.codenerix.com>`_.

You can find some working examples in GITHUB at `django-codenerix-examples <https://github.com/codenerix/django-codenerix-examples>`_ project.

**********
Quickstart
**********

1. Install this package::

    sudo pip3 install django-codenerix-payments

2. Add "codenerix_payments" to your INSTALLED_APPS setting like this::

    INSTALLED_APPS = [
        ...
        'codenerix_payments',
    ]

3. Since Codenerix Payments is a library, you only need to import its parts into your project and use them.

*********************
Payment notifications
*********************

When Redsys or Yeepay notifies a payment (the ``success`` action of the
payment URL), the package calls the view named by the request's ``reverse``:
``payment_paid(request, locator, answer)`` on a class-based view, or the
view function itself as ``func(request, "paid", locator, answer, 0)``.

The call is made after every such notification, refused and forged ones
included (a wrong signature, another order, a denied response, a wrong
amount). It is not made when the request was already paid (Redsys error
PS07, Yeepay ``ALREADY_OK``), nor when the notification ends in a server
error. So the call is not proof of payment: act only when
``answer.get("result") == "OK"`` and ``"error" not in answer``. For Yeepay,
``answer["result"]`` is ``"OK"`` also on some refusals (for example a wrong
order, merchant, status or amount); only the ``"error"`` key tells them
apart.
``PaymentRequest.is_paid()`` gives the stored state.

*************
Documentation
*************

Coming soon... do you help us?

You can get in touch with us `here <https://codenerix.com/contact/>`_.
