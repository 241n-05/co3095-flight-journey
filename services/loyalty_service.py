import json
import os
from dataclasses import asdict
from typing import Optional

from models.booking import Booking
from models.flight import Flight
from models.loyalty import LoyaltyAccount

FARE_CLASS_BASE_POINTS = {
    "economy": 100,
    "premium economy": 150,
    "business": 250,
    "first": 400,
}

TIER_MULTIPLIERS = {
    "Bronze": 1.0,
    "Silver": 1.2,
    "Gold": 1.5,
}

EARNING_STATUSES = {"confirmed", "completed"}
CANCELLED_STATUSES = {"cancelled", "canceled"}


class LoyaltyService:
    """This handles the customer loyalty accounts."""

    def __init__(self, store_path: str = "data/loyalty.json"):
        self.store_path = store_path

    def _load_accounts(self) -> list:
        """This loads all the loyalty account records from the JSON store."""
        if not os.path.isfile(self.store_path):
            return []

        with open(self.store_path, "r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, list):
            raise ValueError("Loyalty store format is invalid.")

        for record in data:
            if not isinstance(record, dict):
                raise ValueError("Loyalty store contains an invalid account.")
            self._record_to_account(record)
            awarded = record.get("awarded_bookings", [])
            if not isinstance(awarded, list):
                raise ValueError("Loyalty store contains an invalid account.")

        return data

    def _save_accounts(self, accounts: list) -> None:
        """This writes all the loyalty account records to the JSON store."""
        parent_dir = os.path.dirname(self.store_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

        with open(self.store_path, "w", encoding="utf-8") as file:
            json.dump(accounts, file, indent=2)

    @staticmethod
    def _clean_user_id(user_id: str) -> str:
        return user_id.strip() if isinstance(user_id, str) else ""

    @staticmethod
    def _normalize_fare_class(fare_class: str) -> str:
        if not isinstance(fare_class, str):
            return ""
        return " ".join(fare_class.strip().lower().split())

    @staticmethod
    def _normalize_tier(tier: str) -> str:
        if not isinstance(tier, str):
            return ""
        return tier.strip().title()

    @staticmethod
    def _record_to_account(record: dict) -> LoyaltyAccount:
        """This converts a JSON record into a LoyaltyAccount with a synced tier."""
        account_id = record.get("account_id")
        user_id = record.get("user_id")
        points = record.get("points")
        if (
                not isinstance(account_id, str)
                or not isinstance(user_id, str)
                or isinstance(points, bool)
                or not isinstance(points, int)
                or points < 0
        ):
            raise ValueError("Loyalty store contains an invalid account.")
        account = LoyaltyAccount(
            account_id=account_id,
            user_id=user_id,
            points=points,
        )
        account.tier = account.calculate_tier()
        return account

    @staticmethod
    def _public_account(account: LoyaltyAccount) -> dict:
        return asdict(account)

    @staticmethod
    def _find_record(accounts: list, user_id: str) -> Optional[dict]:
        for record in accounts:
            existing_id = record.get("user_id", "")
            if isinstance(existing_id, str) and existing_id.strip() == user_id:
                return record
        return None

    def calculate_points(self, fare_class: str, tier: str = "Bronze") -> dict:
        """This calculates loyalty points earned for a fare class and tier."""
        normalized_fare = self._normalize_fare_class(fare_class)
        if normalized_fare not in FARE_CLASS_BASE_POINTS:
            return {
                "success": False,
                "error": (
                    "Invalid fare class. Supported classes: "
                    f"{', '.join(name.title() for name in FARE_CLASS_BASE_POINTS)}."
                ),
            }

        normalized_tier = self._normalize_tier(tier)
        if normalized_tier not in TIER_MULTIPLIERS:
            return {
                "success": False,
                "error": f"Invalid loyalty tier. Supported tiers: {', '.join(TIER_MULTIPLIERS)}.",
            }

        base_points = FARE_CLASS_BASE_POINTS[normalized_fare]
        multiplier = TIER_MULTIPLIERS[normalized_tier]
        earned = round(base_points * multiplier)

        return {
            "success": True,
            "points": earned,
            "fare_class": normalized_fare.title(),
            "tier": normalized_tier,
        }

    def create_account(self, user_id):
        """This creates a loyalty account."""
        cleaned_user_id = self._clean_user_id(user_id)
        if not cleaned_user_id:
            return {"success": False, "error": "User ID is required."}

        try:
            accounts = self._load_accounts()
        except json.JSONDecodeError:
            return {"success": False, "error": "Loyalty store contains invalid JSON."}
        except ValueError as err:
            return {"success": False, "error": str(err)}

        if self._find_record(accounts, cleaned_user_id) is not None:
            return {
                "success": False,
                "error": "A loyalty account already exists for this user.",
            }

        existing_ids = {record.get("account_id") for record in accounts}
        next_num = len(accounts) + 1
        while f"LOY-{next_num:04d}" in existing_ids:
            next_num += 1

        account = LoyaltyAccount(
            account_id=f"LOY-{next_num:04d}",
            user_id=cleaned_user_id,
            points=0,
            tier="Bronze",
        )
        record = asdict(account)
        record["awarded_bookings"] = []
        accounts.append(record)
        self._save_accounts(accounts)

        return {"success": True, "account": self._public_account(account)}

    def add_points(self, user_id, points):
        """This will be adding points to a loyalty account."""
        cleaned_user_id = self._clean_user_id(user_id)
        if not cleaned_user_id:
            return {"success": False, "error": "User ID is required."}

        if isinstance(points, bool) or not isinstance(points, int) or points <= 0:
            return {"success": False, "error": "Points must be a positive whole number."}

        try:
            accounts = self._load_accounts()
        except json.JSONDecodeError:
            return {"success": False, "error": "Loyalty store contains invalid JSON."}
        except ValueError as err:
            return {"success": False, "error": str(err)}

        record = self._find_record(accounts, cleaned_user_id)
        if record is None:
            return {"success": False, "error": "Loyalty account not found."}

        account = self._record_to_account(record)
        previous_tier = account.tier
        account.add_points(points)
        record["points"] = account.points
        record["tier"] = account.tier
        self._save_accounts(accounts)

        return {
            "success": True,
            "points_added": points,
            "previous_tier": previous_tier,
            "tier_upgraded": account.tier != previous_tier,
            "account": self._public_account(account),
        }

    def award_flight_points(
            self,
            user_id: str,
            fare_class: str,
            status: str = "Confirmed",
            booking_reference: Optional[str] = None,
    ) -> dict:
        """This awards loyalty points for a flight based on fare class, tier, and status."""
        cleaned_user_id = self._clean_user_id(user_id)
        if not cleaned_user_id:
            return {"success": False, "error": "User ID is required."}

        cleaned_status = status.strip().lower() if isinstance(status, str) else ""
        if cleaned_status not in EARNING_STATUSES and cleaned_status not in CANCELLED_STATUSES:
            return {
                "success": False,
                "error": "Flight status must be Confirmed, Completed, or Cancelled.",
            }

        normalized_fare = self._normalize_fare_class(fare_class)
        if normalized_fare not in FARE_CLASS_BASE_POINTS:
            return {
                "success": False,
                "error": (
                    "Invalid fare class. Supported classes: "
                    f"{', '.join(name.title() for name in FARE_CLASS_BASE_POINTS)}."
                ),
            }

        cleaned_ref = None
        if booking_reference is not None:
            cleaned_ref = booking_reference.strip() if isinstance(booking_reference, str) else ""
            if not cleaned_ref:
                return {"success": False, "error": "Booking reference cannot be empty."}

        try:
            accounts = self._load_accounts()
        except json.JSONDecodeError:
            return {"success": False, "error": "Loyalty store contains invalid JSON."}
        except ValueError as err:
            return {"success": False, "error": str(err)}

        record = self._find_record(accounts, cleaned_user_id)
        if record is None:
            return {"success": False, "error": "Loyalty account not found."}

        account = self._record_to_account(record)
        previous_tier = account.tier

        # Cancelled flights earn no points and leave the account unchanged
        if cleaned_status in CANCELLED_STATUSES:
            return {
                "success": True,
                "points_earned": 0,
                "previous_tier": previous_tier,
                "tier_upgraded": False,
                "account": self._public_account(account),
                "message": "Cancelled flights do not earn loyalty points.",
            }

        awarded_bookings = record.setdefault("awarded_bookings", [])
        if cleaned_ref is not None and cleaned_ref in awarded_bookings:
            return {
                "success": False,
                "error": "Loyalty points have already been awarded for this booking.",
            }

        points_earned = self.calculate_points(normalized_fare, previous_tier)["points"]
        account.add_points(points_earned)
        record["points"] = account.points
        record["tier"] = account.tier
        if cleaned_ref is not None:
            awarded_bookings.append(cleaned_ref)
        self._save_accounts(accounts)

        return {
            "success": True,
            "points_earned": points_earned,
            "previous_tier": previous_tier,
            "tier_upgraded": account.tier != previous_tier,
            "account": self._public_account(account),
        }

    def award_booking_points(self, booking: Booking, flight: Flight) -> dict:
        """This awards loyalty points for an existing Booking and its matching Flight."""
        if booking.flight_id != flight.flight_id:
            return {"success": False, "error": "Flight does not match the booking."}

        return self.award_flight_points(
            user_id=booking.user_id,
            fare_class=flight.travel_class,
            status=booking.status,
            booking_reference=booking.booking_reference,
        )

    def redeem_points(self, user_id, points):
        """redeems loyalty points."""
        pass

    def get_account(self, user_id):
        """It's going to retrieve a user's loyalty account."""
        cleaned_user_id = self._clean_user_id(user_id)
        if not cleaned_user_id:
            return {"success": False, "error": "User ID is required."}

        try:
            accounts = self._load_accounts()
        except json.JSONDecodeError:
            return {"success": False, "error": "Loyalty store contains invalid JSON."}
        except ValueError as err:
            return {"success": False, "error": str(err)}

        record = self._find_record(accounts, cleaned_user_id)
        if record is None:
            return {"success": False, "error": "Loyalty account not found."}

        account = self._record_to_account(record)
        return {"success": True, "account": self._public_account(account)}