"""Warm CPU evaluation on separate synthetic calibration and holdout reports."""

from contextlib import closing
import argparse
import json
import math
import os
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import median
from time import perf_counter

from qdrant_client import QdrantClient

from quest.demo_data import DEMO, SEEDS
from quest.storage import LocalEmbedder, QdrantStore
from quest.triage import Policy, Report

# A duplicate label is its expected parent ID. Other labels are ticket statuses.
CALIBRATION = (
    ("TKT-104", DEMO["Duplicate report"]),
    ("open", DEMO["New issue"]),
    ("needs_review", DEMO["Needs review"]),
    ("TKT-201", Report("Forgot password link never comes", "I asked for a password recovery message but nothing was sent to my inbox.", "Account")),
    ("TKT-303", Report("Order arrived broken", "My parcel came in a smashed carton and the product inside was damaged.", "Delivery")),
    ("open", Report("Cannot change display name", "The save button for my new display name stays disabled even after I edit it.", "Account")),
    ("open", Report("Wrong total on receipt", "The downloaded receipt displays the total in the wrong currency for my order.", "Checkout")),
    ("needs_review", Report("Double billed?", "The card shows two lines.", "Checkout")),
)

HOLDOUT = (
    ("TKT-105", Report("Two charges for one purchase", "I only checked out once yet my bank statement lists the same card payment twice.", "Checkout")),
    ("TKT-106", Report("Apple Pay option disappeared", "On Safari on my iPhone, the Apple Pay payment button is no longer shown.", "Checkout")),
    ("TKT-202", Report("Authenticator passcode rejected", "I cannot sign in because every six-digit one-time passcode from my authenticator is rejected.", "Account")),
    ("TKT-203", Report("Account avatar won't upload", "I get an error when I try to upload a JPEG as my profile picture in settings.", "Account")),
    ("TKT-301", Report("Parcel status hasn't moved", "My package has been listed as in transit for several days with no tracking updates.", "Delivery")),
    ("TKT-302", Report("Delivered scan but nothing received", "The carrier marked my package delivered this morning but there was no parcel at my front door.", "Delivery")),
    ("open", Report("Screen reader skips Pay button", "Keyboard navigation reaches the address, but a screen reader never announces the payment button.", "Checkout")),
    ("open", Report("Cannot export privacy data", "The account page offers no way to download the archive of my personal data.", "Account")),
    ("open", Report("Delivery surcharge is incorrect", "The parcel arrived on time, but my invoice added a remote area fee for a downtown address.", "Delivery")),
    ("needs_review", Report("Payment", "Something changed overnight.", "Checkout")),
    ("needs_review", Report("Login trouble", "I keep getting an error.", "Account")),
    ("needs_review", Report("Delivery", "Where is it?", "Delivery")),
)


def predicted(decision):
    return decision.parent_ticket_id or decision.status


def calibrate(store):
    samples = [(label, report, store.search(report)) for label, report in CALIBRATION]

    def rank(policy):
        false_links = misses = 0
        for label, report, candidates in samples:
            result = predicted(policy.decide(report, candidates))
            false_links += result.startswith("TKT-") and result != label
            misses += result != label
        # Minimize wrong links before optimizing overall accuracy.
        return false_links, misses, -policy.duplicate_score, -policy.duplicate_margin, policy.review_score

    grid = (
        Policy(review, duplicate, margin)
        for review, duplicate, margin in product(
            (0.72, 0.75, 0.78, 0.80, 0.82), (0.82, 0.84, 0.86, 0.88, 0.90), (0.02, 0.03, 0.04, 0.05)
        )
        if review < duplicate
    )
    chosen = min(grid, key=rank)
    return chosen, {"reports": len(samples), "correct": len(samples) - rank(chosen)[1]}


def run(store, policy):
    counts = Counter()
    elapsed = []
    outcomes = []
    for label, report in HOLDOUT:
        started = perf_counter()
        candidates = store.search(report)
        result = predicted(policy.decide(report, candidates))
        elapsed.append((perf_counter() - started) * 1000)
        counts["correct"] += label == result
        counts["expected_duplicates"] += label.startswith("TKT-")
        counts["predicted_duplicates"] += result.startswith("TKT-")
        counts["correct_links"] += label.startswith("TKT-") and label == result
        outcomes.append({"expected": label, "actual": result, "top_score": round(candidates[0].score, 3)})
    return {
        "reports": len(HOLDOUT),
        **counts,
        "duplicate_precision": counts["correct_links"] / counts["predicted_duplicates"] if counts["predicted_duplicates"] else None,
        "duplicate_recall": counts["correct_links"] / counts["expected_duplicates"],
        "median_ms": round(median(elapsed), 1),
        "p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * 0.95) - 1], 1),
        "outcomes": outcomes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrate", action="store_true", help="Print calibration results without consulting the holdout.")
    args = parser.parse_args()
    cache = Path(os.getenv("QUEST_HOME", ".quest")) / "models"
    with closing(QdrantClient(":memory:")) as client:
        store = QdrantStore(client, LocalEmbedder(cache))
        for ticket_id, report in SEEDS:
            store.seed(ticket_id, report)
        if args.calibrate:
            policy, results = calibrate(store)
            output = {"policy": vars(policy), "calibration": results}
        else:
            policy = Policy.from_env()
            output = {"policy": vars(policy), "holdout": run(store, policy)}
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
