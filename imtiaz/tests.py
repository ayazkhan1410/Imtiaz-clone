import hashlib
import hmac
import json
import time

from django.test import TestCase, override_settings

from imtiaz.models import Cart, Category, MyUser, Order, Product, ShippingAddress

SECRET = "whsec_only_for_tests"


@override_settings(STRIPE_WEBHOOK_SECRET=SECRET)
class StripeWebhookTests(TestCase):

    def setUp(self):
        user = MyUser.objects.create(email="shopper@example.com", username="shopper")
        category = Category.objects.create(name="Fruits", description="Fresh fruit")
        product = Product.objects.create(
            category=category, name="Apple", description="Red", orignal_price=300,
            discount_percentage=0, in_stock=5,
        )
        cart = Cart.objects.create(user=user, product=product, quantity=1)
        address = ShippingAddress.objects.create(
            cart=cart, name="Test", last_name="Shopper", address="1 Test Street", city="Test City",
            state="Test", zip_code="00000", email=user.email, phone_number="0000000000",
        )
        self.order = Order.objects.create(user=user, shipping_address=address, total_price=300)

    def send(self, event_type, secret=SECRET):
        body = json.dumps({
            "id": "evt_test", "object": "event", "type": event_type,
            "data": {"object": {"object": "payment_intent", "metadata": {"order_id": self.order.id}}},
        })
        now = int(time.time())
        signature = hmac.new(secret.encode(), f"{now}.{body}".encode(), hashlib.sha256).hexdigest()
        return self.client.post(
            "/webhook/", body, content_type="application/json",
            headers={"Stripe-Signature": f"t={now},v1={signature}"},
        )

    def test_paid_and_failed_events_update_the_order(self):
        for event_type, status in (
            ("payment_intent.succeeded", Order.COMPLETED),
            ("payment_intent.payment_failed", Order.CANCELLED),
        ):
            with self.subTest(event=event_type):
                self.assertEqual(self.send(event_type).status_code, 200)
                self.order.refresh_from_db()
                self.assertEqual(self.order.status, status)

    def test_wrong_signature_is_rejected(self):
        self.assertEqual(self.send("payment_intent.succeeded", secret="other").status_code, 400)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.PENDING)

    @override_settings(STRIPE_WEBHOOK_SECRET="")
    def test_missing_secret_rejects_events(self):
        self.assertEqual(self.send("payment_intent.succeeded", secret="").status_code, 503)
