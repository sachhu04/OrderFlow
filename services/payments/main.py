from shared.http import create_app
from .ledger import router

app = create_app("payments")
app.include_router(router)
