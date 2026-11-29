"""Synthetic support tickets and sample inputs for the dashboard."""

from quest.triage import Report

SEEDS = (
    ("TKT-104", Report("Promo code breaks checkout", "Checkout returns an error after I apply a discount code and submit payment.", "Checkout")),
    ("TKT-105", Report("Card charged twice", "My payment card shows two completed charges after I placed a single order.", "Checkout")),
    ("TKT-106", Report("Apple Pay button missing", "The Apple Pay button is gone from checkout on my iPhone in Safari.", "Checkout")),
    ("TKT-201", Report("Password reset email never arrives", "I requested a link to reset my password several times but no email arrived.", "Account")),
    ("TKT-202", Report("Sign-in rejects authentication code", "The login form refuses every six-digit code from my authenticator app.", "Account")),
    ("TKT-203", Report("Profile photo upload fails", "Uploading a JPEG profile picture returns an error on the account settings page.", "Account")),
    ("TKT-301", Report("Tracking stuck in transit", "My parcel tracking has shown in transit for five days without an update.", "Delivery")),
    ("TKT-302", Report("Package marked delivered but missing", "Tracking says the parcel was delivered today but there is nothing at my door.", "Delivery")),
    ("TKT-303", Report("Damaged item in delivery", "The shipment arrived in a crushed box and the item inside is broken.", "Delivery")),
)

DEMO = {
    "Duplicate report": Report("Discount code causes a payment error", "Checkout fails when I enter a promo code and try to pay for my order.", "Checkout"),
    "New issue": Report("Street address form loses apartment number", "The delivery address editor removes my apartment number whenever I save my changes.", "Delivery"),
    "Needs review": Report("Cannot complete checkout", "It still does not work.", "Checkout"),
}
