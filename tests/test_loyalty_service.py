import json
import os
import tempfile
import unittest
from datetime import date, datetime

from models.booking import Booking
from models.flight import Flight
from models.loyalty import LoyaltyAccount
from models.passenger import Passenger
from services.loyalty_service import LoyaltyService


class TestLoyaltyAccount(unittest.TestCase):
    def test_calculate_tier_thresholds(self):
        cases = [
            (0, "Bronze"),
            (999, "Bronze"),
            (1000, "Silver"),
            (4999, "Silver"),
            (5000, "Gold"),
            (12000, "Gold"),
        ]
        for points, expected_tier in cases:
            with self.subTest(points=points):
                account = LoyaltyAccount("LOY-0001", "USR-0001", points=points)
                self.assertEqual(account.calculate_tier(), expected_tier)

    def test_account_add_points_updates_tier_and_rejects_invalid_values(self):
        account = LoyaltyAccount("LOY-0001", "USR-0001")
        account.add_points(1000)
        self.assertEqual(account.points, 1000)
        self.assertEqual(account.tier, "Silver")

        account.add_points(4000)
        self.assertEqual(account.points, 5000)
        self.assertEqual(account.tier, "Gold")

        for bad_points in [-1, 10.5, "100", True, False]:
            with self.subTest(points=bad_points):
                with self.assertRaises(ValueError):
                    account.add_points(bad_points)


class TestLoyaltyService(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store_path = os.path.join(self.temp_dir.name, "loyalty.json")
        self.service = LoyaltyService(store_path=self.store_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _load_saved(self):
        with open(self.store_path, "r", encoding="utf-8") as file:
            return json.load(file)

    def _make_booking_and_flight(self, travel_class="Premium Economy", status="Confirmed", flight_id="FL-100"):
        passenger = Passenger(
            passenger_id="P-001",
            first_name="Alice",
            last_name="Smith",
            date_of_birth=date(2005, 6, 15),
            passport_number="123456789",
        )
        flight = Flight(
            flight_id=flight_id,
            origin="LHR",
            destination="FCO",
            departure_time=datetime(2027, 1, 20, 10, 0),
            arrival_time=datetime(2027, 1, 20, 13, 30),
            price=250.0,
            seat_capacity=150,
            seats_available=40,
            travel_class=travel_class,
        )
        booking = Booking(
            booking_reference="BK-001",
            user_id="USR-0001",
            flight_id="FL-100",
            passengers=[passenger],
            total_price=250.0,
            status=status,
        )
        return booking, flight

    def test_create_account_saves_bronze_account_to_json(self):
        result = self.service.create_account("  USR-0001 ")

        self.assertTrue(result["success"])
        self.assertEqual(result["account"]["account_id"], "LOY-0001")
        self.assertEqual(result["account"]["user_id"], "USR-0001")
        self.assertEqual(result["account"]["points"], 0)
        self.assertEqual(result["account"]["tier"], "Bronze")
        self.assertNotIn("awarded_bookings", result["account"])

        saved = self._load_saved()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["account_id"], "LOY-0001")

    def test_create_account_rejects_duplicate_and_blank_user_id(self):
        self.assertTrue(self.service.create_account("USR-0001")["success"])
        self.assertFalse(self.service.create_account("USR-0001")["success"])
        self.assertFalse(self.service.create_account("")["success"])
        self.assertFalse(self.service.create_account("   ")["success"])

    def test_get_account_returns_saved_account_and_rejects_missing_or_blank(self):
        self.service.create_account("USR-0001")

        found = self.service.get_account("  USR-0001 ")
        self.assertTrue(found["success"])
        self.assertEqual(found["account"]["user_id"], "USR-0001")
        self.assertNotIn("awarded_bookings", found["account"])

        self.assertFalse(self.service.get_account("USR-9999")["success"])
        self.assertFalse(self.service.get_account("   ")["success"])

    def test_add_points_upgrades_tier_and_persists(self):
        self.service.create_account("USR-0001")

        below_silver = self.service.add_points("USR-0001", 999)
        self.assertTrue(below_silver["success"])
        self.assertFalse(below_silver["tier_upgraded"])
        self.assertEqual(below_silver["account"]["tier"], "Bronze")

        to_silver = self.service.add_points("USR-0001", 1)
        self.assertTrue(to_silver["success"])
        self.assertTrue(to_silver["tier_upgraded"])
        self.assertEqual(to_silver["previous_tier"], "Bronze")
        self.assertEqual(to_silver["account"]["tier"], "Silver")

        to_gold = self.service.add_points("USR-0001", 4000)
        self.assertTrue(to_gold["success"])
        self.assertTrue(to_gold["tier_upgraded"])
        self.assertEqual(to_gold["previous_tier"], "Silver")
        self.assertEqual(to_gold["account"]["points"], 5000)
        self.assertEqual(to_gold["account"]["tier"], "Gold")

        saved = self._load_saved()[0]
        self.assertEqual(saved["points"], 5000)
        self.assertEqual(saved["tier"], "Gold")

    def test_add_points_rejects_invalid_points_and_unknown_user(self):
        self.service.create_account("USR-0001")

        for bad_points in [0, -10, 12.5, "100", True, False]:
            with self.subTest(points=bad_points):
                self.assertFalse(self.service.add_points("USR-0001", bad_points)["success"])

        self.assertFalse(self.service.add_points("USR-9999", 100)["success"])
        self.assertFalse(self.service.add_points("", 100)["success"])

    def test_calculate_points_for_all_fare_classes_and_tiers(self):
        expected = [
            ("Economy", "Bronze", 100),
            ("Economy", "Silver", 120),
            ("Economy", "Gold", 150),
            ("Premium Economy", "Bronze", 150),
            ("Premium Economy", "Silver", 180),
            ("Premium Economy", "Gold", 225),
            ("Business", "Bronze", 250),
            ("Business", "Silver", 300),
            ("Business", "Gold", 375),
            ("First", "Bronze", 400),
            ("First", "Silver", 480),
            ("First", "Gold", 600),
        ]
        for fare_class, tier, points in expected:
            with self.subTest(fare_class=fare_class, tier=tier):
                result = self.service.calculate_points(fare_class, tier)
                self.assertTrue(result["success"])
                self.assertEqual(result["points"], points)

    def test_calculate_points_is_case_and_whitespace_insensitive(self):
        result = self.service.calculate_points("  premium   economy ", " gold ")
        self.assertTrue(result["success"])
        self.assertEqual(result["points"], 225)
        self.assertEqual(result["fare_class"], "Premium Economy")
        self.assertEqual(result["tier"], "Gold")

    def test_calculate_points_rejects_invalid_fare_class_or_tier(self):
        self.assertFalse(self.service.calculate_points("Luxury", "Bronze")["success"])
        self.assertFalse(self.service.calculate_points("", "Bronze")["success"])
        self.assertFalse(self.service.calculate_points("Economy", "Platinum")["success"])

    def test_award_flight_points_uses_current_tier_then_upgrades(self):
        self.service.create_account("USR-0001")
        self.service.add_points("USR-0001", 900)

        # Earns Bronze points (250) for this flight, then upgrades to Silver after passing 1000
        first = self.service.award_flight_points("USR-0001", "Business")
        self.assertTrue(first["success"])
        self.assertEqual(first["points_earned"], 250)
        self.assertEqual(first["previous_tier"], "Bronze")
        self.assertTrue(first["tier_upgraded"])
        self.assertEqual(first["account"]["points"], 1150)
        self.assertEqual(first["account"]["tier"], "Silver")

        # Now that the user is Silver, this flight earns (300) points
        second = self.service.award_flight_points("USR-0001", "Business")
        self.assertTrue(second["success"])
        self.assertEqual(second["points_earned"], 300)
        self.assertFalse(second["tier_upgraded"])
        self.assertEqual(second["account"]["points"], 1450)

        # Add enough  points to reach Gold (5000), then check that a First class flight earns 600 points.
        self.service.add_points("USR-0001", 3550)
        third = self.service.award_flight_points("USR-0001", "First")
        self.assertTrue(third["success"])
        self.assertEqual(third["points_earned"], 600)
        self.assertEqual(third["account"]["points"], 5600)
        self.assertEqual(third["account"]["tier"], "Gold")

    def test_award_flight_points_accepts_completed_status(self):
        self.service.create_account("USR-0001")
        result = self.service.award_flight_points("USR-0001", "Economy", status="completed")

        self.assertTrue(result["success"])
        self.assertEqual(result["points_earned"], 100)
        self.assertEqual(result["account"]["points"], 100)

    def test_cancelled_flights_earn_nothing(self):
        self.service.create_account("USR-0001")
        self.service.add_points("USR-0001", 1000)

        for status in ["Cancelled", " cancelled ", "canceled"]:
            with self.subTest(status=status):
                result = self.service.award_flight_points(
                    "USR-0001",
                    "First",
                    status=status,
                    booking_reference="BK-CXL",
                )
                self.assertTrue(result["success"])
                self.assertEqual(result["points_earned"], 0)
                self.assertFalse(result["tier_upgraded"])
                self.assertEqual(result["account"]["points"], 1000)
                self.assertEqual(result["account"]["tier"], "Silver")
                self.assertIn("cancelled", result["message"].lower())

        # Cancelling shouldn't block this booking from earning points if it's confirmed later
        confirmed = self.service.award_flight_points(
            "USR-0001",
            "Economy",
            status="Confirmed",
            booking_reference="BK-CXL",
        )
        self.assertTrue(confirmed["success"])
        self.assertEqual(confirmed["points_earned"], 120)

    def test_rejects_duplicate_booking_reference(self):
        self.service.create_account("USR-0001")

        first = self.service.award_flight_points(
            "USR-0001", "Economy", booking_reference="BK-100"
        )
        duplicate = self.service.award_flight_points(
            "USR-0001", "Economy", booking_reference=" BK-100 "
        )
        self.assertTrue(first["success"])
        self.assertFalse(duplicate["success"])
        self.assertEqual(self.service.get_account("USR-0001")["account"]["points"], 100)

    def test_rejects_invalid_status_fare_class_or_blank_booking_reference(self):
        self.service.create_account("USR-0001")

        self.assertFalse(
            self.service.award_flight_points("USR-0001", "Economy", status="Pending")["success"]
        )
        self.assertFalse(
            self.service.award_flight_points("USR-0001", "Economy", status="")["success"]
        )
        self.assertFalse(
            self.service.award_flight_points("USR-0001", "Cargo")["success"]
        )
        self.assertFalse(
            self.service.award_flight_points("USR-0001", "Economy", booking_reference="   ")["success"]
        )
        self.assertFalse(
            self.service.award_flight_points("USR-9999", "Economy")["success"]
        )

    def test_award_booking_points_with_booking_and_flight_models(self):
        self.service.create_account("USR-0001")
        booking, flight = self._make_booking_and_flight(
            travel_class="Premium Economy",
            status="Confirmed",
        )

        result = self.service.award_booking_points(booking, flight)
        self.assertTrue(result["success"])
        self.assertEqual(result["points_earned"], 150)
        self.assertEqual(result["account"]["points"], 150)

        duplicate = self.service.award_booking_points(booking, flight)
        self.assertFalse(duplicate["success"])
        self.assertEqual(self.service.get_account("USR-0001")["account"]["points"], 150)

    def test_award_booking_points_cancelled_and_mismatched_flight(self):
        self.service.create_account("USR-0001")
        cancelled_booking, flight = self._make_booking_and_flight(status="Cancelled")

        cancelled = self.service.award_booking_points(cancelled_booking, flight)
        self.assertTrue(cancelled["success"])
        self.assertEqual(cancelled["points_earned"], 0)
        self.assertEqual(cancelled["account"]["points"], 0)

        valid_booking, wrong_flight = self._make_booking_and_flight(flight_id="FL-999")
        mismatched = self.service.award_booking_points(valid_booking, wrong_flight)
        self.assertFalse(mismatched["success"])

    def test_methods_reject_corrupt_json_store(self):
        bad_payloads = [
            "{not valid json",
            "{}",
            '[{"account_id": "LOY-0001", "user_id": "USR-0001", "points": -5}]',
            '[{"account_id": "LOY-0001", "user_id": "USR-0001", "points": 100, "awarded_bookings": "bad"}]',
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                with open(self.store_path, "w", encoding="utf-8") as file:
                    file.write(payload)
                self.assertFalse(self.service.create_account("USR-0001")["success"])
                self.assertFalse(self.service.get_account("USR-0001")["success"])
                self.assertFalse(self.service.add_points("USR-0001", 50)["success"])
                self.assertFalse(self.service.award_flight_points("USR-0001", "Economy")["success"])


if __name__ == "__main__":
    unittest.main()