"""Execute in each owner process with DB_OWNER and its own DATABASE_URL."""

import os
from shared import db


def seed():
    if os.environ["DB_OWNER"] == "orders":
        from services.orders.auth import hasher

        with db.engine.begin() as c:
            db.run(
                c,
                """INSERT INTO users(id,email,password_hash,role) VALUES(:id,:email,:pw,'admin')
                       ON CONFLICT(email) DO NOTHING""",
                id=db.uid(),
                email=os.environ["ADMIN_EMAIL"].lower(),
                pw=hasher.hash(os.environ["ADMIN_PASSWORD"]),
            )
        return
    from shared.product_contracts import Product
    from services.inventory.catalogue import save_product, movement

    goods = [
        (
            "notebook",
            "Field Notes Journal",
            "Stationery",
            1800,
            36,
            "Linen-bound dot-grid notebook with 160 ivory pages and a lay-flat spine.",
        ),
        (
            "pens",
            "Precision Rollerball Set",
            "Stationery",
            2400,
            28,
            "Three graphite-finish rollerballs with refillable fine-point black ink.",
        ),
        (
            "tray",
            "Walnut Desk Tray",
            "Desk accessories",
            4200,
            16,
            "A solid walnut catchall with a shallow profile and hand-finished edges.",
        ),
        (
            "lamp",
            "Studio Task Light",
            "Lighting",
            8600,
            12,
            "Adjustable sage desk lamp with a weighted base and soft directional light.",
        ),
        (
            "keyboard",
            "Compact Mechanical Keyboard",
            "Electronics",
            11200,
            20,
            "An ivory compact keyboard with tactile switches and a wired USB connection.",
        ),
        (
            "headphones",
            "Focus Headphones",
            "Electronics",
            9600,
            18,
            "Cushioned over-ear headphones with a closed-back design for focused work.",
        ),
    ]
    for idx, (slug, name, category, price, stock, description) in enumerate(goods, 1):
        with db.engine.begin() as c:
            db.serialize_key(c, "seed:" + slug)
            if db.one(c, "SELECT id FROM products WHERE id=:id", id=slug):
                continue
            p = Product(
                sku=f"OF-{1000 + idx}",
                name=name,
                category=category,
                price=price,
                description=description,
                image=f"/products/{slug}.webp",
            )
            save_product(c, p, slug, True, "seed")
            db.run(c, "UPDATE inventory SET available=:stock WHERE product_id=:id", stock=stock, id=slug)
            movement(c, slug, None, "seed", "ADJUST", stock, 0, "Opening balance")


if __name__ == "__main__":
    seed()
