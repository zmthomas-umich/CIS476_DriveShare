class SimulatedPaymentService:
    # The simulated payment system that performs demo balance transfers.

    def transfer(self, db, payer_id, payee_id, amount, booking_id):
        db.execute("UPDATE users SET balance=balance-? WHERE id=?", (amount, payer_id))
        db.execute("UPDATE users SET balance=balance+? WHERE id=?", (amount, payee_id))
        db.execute("UPDATE bookings SET status='confirmed' WHERE id=?", (booking_id,))


class SecurePaymentProxy:
    # Controls access and validates payments before delegating to the system.

    def __init__(self, payment_service=None):
        self.payment_service = payment_service or SimulatedPaymentService()
    # Establishes the possible outcomes for processing payment.
    def process(self, db, booking, payer_id):
        # Invalid payer.
        if booking["renter_id"] != payer_id:
            raise ValueError("This booking cannot be paid by this user.")
        # Invalid status.
        if booking["status"] != "pending":
            raise ValueError("This booking cannot be paid.")
        # Host cannot pay for their own booking.
        if booking["owner_id"] == payer_id:
            raise ValueError("A host cannot pay for their own booking.")
        # Invalid amount.
        if not isinstance(booking["amount"], int) or booking["amount"] <= 0:
            raise ValueError("Invalid payment amount.")
        # Check the account and balance before transfer.
        payer = db.execute("SELECT balance FROM users WHERE id=?", (payer_id,)).fetchone()
        if not payer:
            raise ValueError("Payment account not found.")
        if payer["balance"] < booking["amount"]:
            raise ValueError("Insufficient demo balance.")

        self.payment_service.transfer(
            db,
            payer_id,
            booking["owner_id"],
            booking["amount"],
            booking["id"],
        )
        return {"amount": booking["amount"]}
