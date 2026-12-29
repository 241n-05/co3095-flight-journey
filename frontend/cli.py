from services.booking_service import BookingService


class FlightJourneyCLI:
    """Text-based interface for the Flight Journey application."""

    def __init__(self):
        self.running = True

    def display_main_menu(self):
        """Display the main application menu."""
        pass

    def handle_main_menu(self):
        """Process user's main menu selection."""
        pass

    def register_user(self):
        """Display user's registration interface."""
        pass

    def login_user(self):
        """Display login interface."""
        pass

    def search_flights(self):
        """Display flight search interface."""
        pass

    def create_booking(self):
        """Display booking interface."""
        pass

    def view_bookings(self, user_id):
        """Display bookings for the logged-in user."""
        result = BookingService().get_user_bookings(user_id)

        if not result["success"]:
            print(result["error"])
            return

        if result["message"]:
            print(result["message"])
            return

        for title, key in (
            ("Upcoming bookings", "upcoming_bookings"),
            ("Past bookings", "past_bookings"),
        ):
            print(title)
            for booking in result[key]:
                print(
                    f'{booking["booking_reference"]} | '
                    f'Flight: {booking["flight_id"]} | '
                    f'Status: {booking["status"]}'
                )

    def cancel_booking(self):
        """Display booking cancellation interface."""
        pass

    def exit_application(self):
        """Exit application."""
        self.running = False

    def run(self):
        """Start application."""
        pass
