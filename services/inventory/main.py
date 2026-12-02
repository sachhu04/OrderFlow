from shared.http import create_app
from . import catalogue, reservations

app = create_app("inventory")
app.include_router(catalogue.public)
app.include_router(catalogue.private)
app.include_router(reservations.router)
