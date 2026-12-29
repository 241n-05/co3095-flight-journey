import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from models.user import User
from services.booking_service import BookingService
from services.flight_service import FlightService
from services.journey_service import JourneyService


NOW = datetime(2027, 1, 10, 10)


def flight(fid="F1", hours=240, capacity=100, available=90, **extra):
    record = {
        "flight_id": fid, "origin": "BHX", "destination": "DOH",
        "departure_time": (NOW + timedelta(hours=hours)).isoformat(),
        "arrival_time": (NOW + timedelta(hours=hours + 7)).isoformat(),
        "price": 200, "seat_capacity": capacity, "seats_available": available,
        "is_international": True, "gate": "A5", "travel_class": "Economy",
    }
    record.update(extra)
    return record


def booking(ref="B1", fid="F1", fare="flexible", user="U1", status="Confirmed", **extra):
    record = {
        "booking_reference": ref, "flight_id": fid, "user_id": user,
        "fare_type": fare, "status": status, "total_price": 200,
        "passengers": [{"first_name": "Test", "last_name": "Passenger",
                        "passport_number": "TEST123", "seat": "10A"}],
    }
    record.update(extra)
    return record


class TestJourneyService(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        directory = Path(self.temp.name)
        self.bookings_path = directory / "bookings.json"
        self.flights_path = directory / "flights.json"
        self.service = JourneyService(self.bookings_path, self.flights_path)
        self.admin = User("A1", "Test", "Admin", "admin@example.test", "", role="admin")
        self.customer = User("U1", "Test", "Customer", "user@example.test", "")
        self.seed([booking()], [flight()])

    def tearDown(self):
        self.temp.cleanup()

    def seed(self, bookings, flights):
        self.bookings_path.write_text(json.dumps(bookings), encoding="utf-8")
        self.flights_path.write_text(json.dumps(flights), encoding="utf-8")

    def saved(self):
        return (json.loads(self.bookings_path.read_text()), json.loads(self.flights_path.read_text()))

    # #18
    def test_refund_rules_and_boundaries(self):
        for fare, hours, refund in [
            ("flexible", 25, 200), ("flexible", 24, 0),
            ("standard", 169, 100), ("standard", 168, 0),
            ("basic", 240, 0),
        ]:
            with self.subTest(fare=fare, hours=hours):
                self.seed([booking(fare=fare)], [flight(hours=hours)])
                result = self.service.cancel_booking("B1", "U1", NOW)
                self.assertTrue(result["success"], result)
                self.assertEqual(result["refund"], refund)
                bookings, flights = self.saved()
                self.assertEqual(bookings[0]["status"], "Cancelled")
                self.assertEqual(flights[0]["seats_available"], 91)

    def test_cancel_rejects_wrong_user_and_repeat(self):
        self.assertFalse(self.service.cancel_booking("B1", "U2", NOW)["success"])
        self.assertTrue(self.service.cancel_booking("B1", "U1", NOW)["success"])
        self.assertFalse(self.service.cancel_booking("B1", "U1", NOW)["success"])
        self.assertEqual(self.saved()[1][0]["seats_available"], 91)

    def test_cancel_past_flight_rejected(self):
        self.seed([booking()], [flight(hours=-1)])
        self.assertFalse(self.service.cancel_booking("B1", "U1", NOW)["success"])
        self.assertEqual(self.saved()[0][0]["status"], "Confirmed")


if __name__ == "__main__":
    unittest.main()
