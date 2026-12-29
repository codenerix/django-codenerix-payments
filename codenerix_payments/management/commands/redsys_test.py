#
# django-codenerix-payments
#
# Codenerix GNU
#
# Project URL : http://www.codenerix.com
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


# Example card:
# Number: 4548 8120 4940 0004
# Caducity: 12/20
# CVV2: 123
# CIP: 123456

import base64
import json
import os
import pathlib
import tempfile
import time
import webbrowser

from codenerix_lib.debugger import Debugger
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.test import RequestFactory

from codenerix_payments.models import (  # type: ignore
    Currency,
    PaymentAnswer,
    PaymentConfirmation,
    PaymentError,
    PaymentRequest,
    redsys_signature,
)


class Command(BaseCommand, Debugger):
    # Show this when the user types help
    help = "Check Redsys library and configuration"

    def add_arguments(self, parser):
        # Named (optional) arguments
        parser.add_argument(
            "--action",
            action="append",
            dest="action",
            help="Actions can be create, success, confirm or cancel",
        )

        # Named (optional) arguments
        parser.add_argument(
            "--id",
            action="store",
            dest="id",
            type=int,
            help="ID of the action (except create)",
        )

        # Named (optional) arguments
        parser.add_argument(
            "--url",
            action="store",
            dest="url",
            help="Confirmation URL from the user to be used in confirm "
            "action if available",
        )

    def signed_notification(self, pr):
        # What Redsys sends when it authorises the payment, signed with the
        # configured key: the request ends up paid, so never on a real setup
        if settings.PAYMENTS.get("meta", {}).get("real", False) or pr.real:
            raise CommandError(
                "The success action marks the request as paid: it only runs "
                "in the test environment",
            )
        params = {
            "Ds_Order": pr.order_ref,
            "Ds_Amount": str(int(pr.total * 100)),
            "Ds_Response": "0000",
            "Ds_AuthorisationCode": "000000",
        }
        paramsb64 = base64.b64encode(json.dumps(params).encode()).decode()
        config = settings.PAYMENTS.get(pr.platform, {})
        return {
            "Ds_SignatureVersion": "HMAC_SHA256_V1",
            "Ds_MerchantParameters": paramsb64,
            "Ds_Signature": redsys_signature(
                base64.b64decode(config.get("auth_key", "")),
                pr.order_ref,
                paramsb64,
                recode=True,
            ),
        }

    def handle(self, *args, **options):
        # Autoconfigure Debugger
        self.set_name("REDSYS")
        self.set_debug()

        # Config
        currency_id = "EUR"

        # Arguments
        actions = options["action"]
        alloptions = actions is None
        cid = None
        if not alloptions:
            for action in actions:
                if action not in ["create", "success", "confirm", "cancel"]:
                    raise CommandError(
                        f"Unknow action '{action}', you can use 'create', "
                        "'success', 'confirm' or 'cancel'",
                    )
            if "confirm" in actions and "cancel" in actions:
                raise CommandError(
                    "Cannot confirm and cancel at the same time",
                )
            for action in ["success", "confirm", "cancel"]:
                if action in actions:
                    cid = options["id"]
                    if cid:
                        self.debug("ID detected: {}".format(cid), color="cyan")
                        break
                    else:
                        self.debug("ID required", color="red")
                        raise CommandError("ID required")

        # Set and get currency
        cs = Currency.objects.filter(iso4217=currency_id)
        if len(cs) == 0:
            c = Currency()
            c.name = "Euro"  # "Dollar"
            c.symbol = "€"  # "$"
            c.iso4217 = currency_id
            c.price = 1.0  # 1.14
            c.save()
            currency = c
        elif len(cs) == 1:
            currency = cs[0]
        else:
            raise OSError(
                "Currency {} found more than once".format(currency_id),
            )

        # The confirmation methods record the caller's IP from a request
        request = RequestFactory().get("/")

        # Payment Request
        if alloptions or "create" in actions:
            self.debug("Creating Payment Request", color="yellow")
            pr = PaymentRequest()
            pr.order = int(time.time())
            pr.reverse = "reverse"
            pr.currency = currency
            pr.platform = "redsys"
            pr.real = False
            pr.total = 12
            try:
                pr.save()
                self.debug(
                    f"Payment Request: Created with ID '{pr.pk}' "
                    f"and LOCATOR '{pr.locator}'",
                    color="green",
                )
            except PaymentError as e:
                self.debug(
                    "Payment Request: ERROR - {}".format(e),
                    color="red",
                )
                raise
        else:
            pr = PaymentRequest.objects.get(pk=cid)
            self.debug(
                f"Payment Request: Restored ID '{pr.pk}' "
                f"and LOCATOR '{pr.locator}' from database",
                color="green",
            )

        # Check if payment hasn't been cancelled before
        if not pr.cancelled:
            # Get Authorization URL
            if alloptions or "confirm" in actions or "cancel" in actions:
                # Get approval URL and show to user
                try:
                    self.debug(
                        "Approval URL: {}".format(pr.get_approval()),
                        color="cyan",
                    )
                except PaymentError as e:
                    self.debug(
                        "Approval URL: ERROR - {}".format(e),
                        color="red",
                    )
                    raise

                # Get confirmation URL
                if options["url"]:
                    # Get confirmation URL from command line
                    confirmation = options["url"]
                    self.debug(
                        "Using confirmation URL from command line: {}".format(
                            confirmation,
                        ),
                        color="yellow",
                    )
                else:
                    # Prepare to jump
                    self.debug("Get Approval INFO", color="cyan")
                    info = pr.get_approval()

                    # In the home directory: a browser packaged as a snap
                    # does not see /tmp
                    fd, filename = tempfile.mkstemp(
                        suffix=".html",
                        prefix="pay_",
                        dir=pathlib.Path.home(),
                        text=True,
                    )

                    try:
                        # Write to disk
                        with os.fdopen(fd, "w") as fp:
                            fp.write(
                                '<form action="'
                                + info["url"]
                                + '" method="POST">',
                            )
                            for key in info["form"]:
                                fp.write(
                                    '<input type="hidden" name="'
                                    + key
                                    + '" value="'
                                    + info["form"][key]
                                    + '"/>',
                                )
                            fp.write('<input type="submit" value="PAGAR!">')
                            fp.write("</form>")

                        # Call browser
                        if not webbrowser.open(pathlib.Path(filename).as_uri()):
                            self.debug(
                                f"No browser could be started, open {filename}",
                                color="yellow",
                            )
                        input("When you are ready to keep going, hit enter!")
                    finally:
                        # Delete temporal file
                        os.unlink(filename)

                    # Get confirmation
                    self.debug(
                        "Visit approval URL and pay, then when Redsys drives "
                        "you to our confirmation site, copy and paste the URL "
                        "here",
                        color="yellow",
                    )
                    confirmation = input("URL: ")

                if (len(confirmation.split("?")) > 1) and (
                    len(confirmation.split("/")) > 1
                ):
                    # Get args
                    url = confirmation.split("?")[0]
                    query = confirmation.split("?")[1]

                    # Process the confirmation URL
                    data = {}
                    for arg in query.split("&"):
                        argsp = arg.split("=")
                        key = argsp[0]
                        value = "=".join(argsp[1:])
                        data[key] = value

                    # Get action
                    action = url.split("/")[-2]
                    if action == "success":
                        if (not alloptions) and ("success" not in actions):
                            raise CommandError(
                                "Not a normal flow payment and not a confirm "
                                "payment action but URL you gave me was "
                                "for a success payment: 1) or you gave me "
                                "a mistaken URL, 2) or you told me to do "
                                "a wrong action",
                            )
                    elif action == "confirm":
                        if (not alloptions) and ("confirm" not in actions):
                            raise CommandError(
                                "Not a normal flow payment and not a confirm "
                                "payment action but URL you gave me was "
                                "for a success payment: 1) or you gave me "
                                "a mistaken URL, 2) or you told me to do "
                                "a wrong action",
                            )
                    elif action == "cancel":
                        if (not alloptions) and ("cancel" not in actions):
                            raise CommandError(
                                "This is not a cancel payment action but "
                                "the URL you gave me was for a cancel "
                                "payment: 1) or you gave me a mistaken "
                                "URL, 2) or you told me to do a wrong action",
                            )
                    else:
                        raise CommandError(
                            "The URL that you gave me is not for a 'success' "
                            "neither 'cancel' payment",
                        )

                    # Payment Confirm or Cancel
                    if action == "confirm":
                        self.debug("Confirm payment", color="blue")
                        pc = PaymentConfirmation()
                        try:
                            pc.confirm(pr, data, request)
                            self.debug("Payment confirmed", color="green")
                        except PaymentError as e:
                            self.debug(
                                "Payment confirmed: ERROR - {}".format(e),
                                color="red",
                            )
                            raise
                    elif action == "cancel":
                        # Payment Confirm
                        self.debug("Cancel payment", color="blue")
                        pc = PaymentConfirmation()
                        try:
                            pc.cancel(pr, data, request)
                            self.debug("Payment canceled", color="yellow")
                        except PaymentError as e:
                            self.debug(
                                "Payment cancel: ERROR - {}".format(e),
                                color="red",
                            )
                            raise
                else:
                    self.debug(
                        "No URL given: stopping process here",
                        color="yellow",
                    )

            elif action == "success":
                self.debug("Remote system payment answered", color="blue")
                pa = PaymentAnswer()
                data = self.signed_notification(pr)
                try:
                    pa.success(pr, data, request)
                except PaymentError as e:
                    self.debug(
                        "Payment not confirmed by the remote system: "
                        f"ERROR - {e}",
                        color="red",
                    )
                    raise

                if not pa.error:
                    self.debug(
                        "Payment successfully confirmed by the remote system",
                        color="green",
                    )
                else:
                    self.debug(
                        "Payment wrongly confirmed by the remote "
                        f"system: {pa.error_txt}",
                        color="red",
                    )

        else:
            raise CommandError(
                "This payment has been cancelled previously, sorry!",
            )
