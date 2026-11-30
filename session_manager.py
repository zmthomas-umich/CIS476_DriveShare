import threading


class SessionManager:
    # One active user at a time, singleton pattern.

    _instance = None
    _instance_lock = threading.Lock()

    @classmethod
    # Returns the singleton instance of SessionManager, creating it if it doesn't exist.
    def get_instance(cls):
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
        return cls._instance
    # The constructor initializes the user ID to None.
    def __init__(self):
        self._user_id = None
    # Set the active user ID, effectively logging in the user.
    def login(self, user_id):
        self._user_id = user_id

    def current_user(self, db):
        if self._user_id is None:
            return None
        return db.execute("SELECT id, name, email, balance FROM users WHERE id=?",
                          (self._user_id,)).fetchone()
    # Clear the active user ID, effectively logging out the user.
    def logout(self):
        self._user_id = None