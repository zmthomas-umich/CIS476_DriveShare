class CarListingBuilder:
    def __init__(self, owner_id):
        self.listing = {
            "owner_id": owner_id,
            "description": "",
            "image": "",
        }

    def set_identity(self, make, model, year):
        self.listing.update(make=make, model=model, year=year)
        return self

    def set_details(self, mileage, location):
        self.listing.update(mileage=mileage, location=location)
        return self

    def set_pricing(self, price):
        self.listing["price"] = price
        return self

    def set_availability(self, available_from, available_to):
        self.listing.update(available_from=available_from, available_to=available_to)
        return self

    def set_description(self, description=""):
        self.listing["description"] = description
        return self

    def set_image(self, image=""):
        self.listing["image"] = image
        return self

    def build(self):
        required = ("make", "model", "year", "mileage", "location", "price",
                    "available_from", "available_to")
        missing = [field for field in required if field not in self.listing]
        if missing:
            raise ValueError("Incomplete car listing: " + ", ".join(missing) + ".")
        return dict(self.listing)
