from abc import ABC, abstractmethod


class WatchObserver(ABC):
    @abstractmethod
    def update(self, db, watch, car, matches):
        pass


class InAppNotificationObserver(WatchObserver):
    def update(self, db, watch, car, matches):
        # Notify only when a watch changes from nonmatching to matching.
        if matches and not watch["matching"]:
            message = (f"{car['year']} {car['make']} {car['model']} is available for your watched dates "
                       f"at ${car['price'] / 100:.2f}/day.")
            db.execute("INSERT INTO notifications(user_id,text) VALUES (?,?)", (watch["user_id"], message))


class WatchSubject:
    def __init__(self, availability_check):
        self._availability_check = availability_check
        self._observers = []
    # Adds an observer to the list of observers if it's not already present.
    def attach(self, observer):
        if observer not in self._observers:
            self._observers.append(observer)
    # Removes an observer from the list of observers if it's present.
    def detach(self, observer):
        if observer in self._observers:
            self._observers.remove(observer)
    # Notifies all observers of a change in the watch status for a specific car.
    def evaluate(self, db, car_id):
        car = db.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
        if not car:
            return
        # Retrieves all watches for the specified car and checks if they match the current car's price and availability.
        watches = db.execute("SELECT * FROM watches WHERE car_id=?", (car_id,)).fetchall()
        for watch in watches:
            matches = (car["price"] <= watch["max_price"] and
                       self._availability_check(db, car, watch["start"], watch["end"]))
            for observer in self._observers:
                observer.update(db, watch, car, matches)
            db.execute("UPDATE watches SET matching=? WHERE id=?", (int(matches), watch["id"]))