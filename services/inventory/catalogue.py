import json
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from shared.product_contracts import Product, Adjustment
from redis.exceptions import RedisError
from shared import db
from shared.contracts import Basket
from shared.http import Limit, Offset, cache, internal

public = APIRouter(prefix="/api/v1/catalog")
private = APIRouter(prefix="/internal/v1", dependencies=[Depends(internal)])


def movement(c, pid, order_id, actor, kind, av, res, reason):
    db.run(
        c,
        """INSERT INTO inventory_movements(product_id,order_id,actor,kind,available_delta,reserved_delta,reason)
                VALUES(:pid,:oid,:actor,:kind,:av,:res,:reason)""",
        pid=pid,
        oid=order_id,
        actor=actor,
        kind=kind,
        av=av,
        res=res,
        reason=reason,
    )


@public.get("/categories")
def categories():
    with db.engine.connect() as c:
        return (
            db.run(c, "SELECT DISTINCT category FROM products WHERE active ORDER BY category")
            .scalars()
            .all()
        )


def catalogue(c, q, category, limit, offset, all_products=False):
    version = db.run(c, "SELECT version FROM catalogue_version").scalar_one()
    params = dict(q=q, category=category, all=all_products, lim=limit, off=offset)
    key = f"catalogue:{version}:{db.fingerprint(params)}"
    try:
        hit = cache.get(key)
    except RedisError:
        hit = None
    if hit:
        page = json.loads(hit)
    else:
        predicate = """(active OR :all) AND (:category='' OR category=:category)
                     AND (name ILIKE '%' || :q || '%' OR sku ILIKE '%' || :q || '%')"""
        page = {
            "items": db.rows(
                c,
                f"SELECT id,sku,name,description,category,price,image,active FROM products WHERE {predicate} ORDER BY created_at,id LIMIT :lim OFFSET :off",
                **params,
            ),
            "total": db.run(
                c, f"SELECT count(*) FROM products WHERE {predicate}", **params
            ).scalar_one(),
        }
        try:
            cache.setex(key, 60, json.dumps(page))
        except RedisError:
            pass
    ids = [p["id"] for p in page["items"]]
    stock = {
        r["product_id"]: r
        for r in db.rows(c, "SELECT * FROM inventory WHERE product_id=ANY(:ids)", ids=ids)
    }
    for product in page["items"]:
        product.update(
            available=stock[product["id"]]["available"], reserved=stock[product["id"]]["reserved"]
        )
    return page


@public.get("/products")
def products(
    q: Annotated[str, Query(max_length=100)] = "",
    category: Annotated[str, Query(max_length=48)] = "",
    limit: Limit = 24,
    offset: Offset = 0,
):
    with db.engine.connect() as c:
        return catalogue(c, q, category, limit, offset)


@public.get("/products/{product_id}")
def detail(product_id: str):
    with db.engine.connect() as c:
        product = db.one(
            c,
            "SELECT p.*,i.available FROM products p JOIN inventory i ON p.id=i.product_id WHERE p.id=:id AND active",
            id=product_id,
        )
        if not product:
            raise HTTPException(404, "Product unavailable")
        return dict(product)


@private.post("/quote")
def quote(basket: Basket):
    with db.engine.connect() as c:
        products = db.rows(
            c,
            "SELECT id AS product_id,name,price FROM products WHERE active AND id=ANY(:ids)",
            ids=[i.product_id for i in basket.items],
        )
        if len(products) != len(basket.items):
            raise HTTPException(409, "One or more products are unavailable")
        quantities = {i.product_id: i.quantity for i in basket.items}
        return [dict(p, quantity=quantities[p["product_id"]]) for p in products]


@private.get("/products")
def admin_products(limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return catalogue(c, "", "", limit, offset, True)


def save_product(c, product, product_id, create, actor):
    data = product.model_dump()
    db.run(c, "INSERT INTO categories(name) VALUES(:category) ON CONFLICT DO NOTHING", **data)
    db.serialize_key(c, "sku:" + product.sku)
    if db.one(c, "SELECT id FROM products WHERE sku=:sku AND id<>:id", sku=product.sku, id=product_id):
        raise HTTPException(409, "SKU already exists")
    if create:
        db.run(
            c,
            """INSERT INTO products(id,sku,name,description,category,price,image,active)
                   VALUES(:id,:sku,:name,:description,:category,:price,:image,:active)""",
            id=product_id,
            **data,
        )
        db.run(c, "INSERT INTO inventory(product_id,available) VALUES(:id,0)", id=product_id)
    elif not db.run(
        c,
        """UPDATE products SET sku=:sku,name=:name,description=:description,category=:category,
                        price=:price,image=:image,active=:active WHERE id=:id""",
        id=product_id,
        **data,
    ).rowcount:
        raise HTTPException(404, "Unknown product")
    movement(
        c,
        product_id,
        None,
        actor,
        "PRODUCT_CREATED" if create else "PRODUCT_UPDATED",
        0,
        0,
        product.name,
    )
    db.run(c, "UPDATE catalogue_version SET version=version+1")
    return dict(id=product_id, **data)


@private.post("/products", status_code=201)
def create_product(product: Product, x_actor: Annotated[str, Header()]):
    with db.engine.begin() as c:
        return save_product(c, product, db.uid(), True, x_actor)


@private.put("/products/{product_id}")
def edit_product(product_id: str, product: Product, x_actor: Annotated[str, Header()]):
    with db.engine.begin() as c:
        return save_product(c, product, product_id, False, x_actor)


@private.post("/products/{product_id}/adjust")
def adjust(product_id: str, data: Adjustment, x_actor: Annotated[str, Header()]):
    with db.engine.begin() as c:
        stock = db.one(
            c,
            """UPDATE inventory SET available=available+:delta WHERE product_id=:id
                           AND available+:delta>=0 RETURNING available,reserved""",
            delta=data.delta,
            id=product_id,
        )
        if not stock:
            raise HTTPException(409, "Adjustment exceeds available stock or product is missing")
        movement(c, product_id, None, x_actor, "ADJUST", data.delta, 0, data.reason)
        return dict(stock)


@private.get("/movements")
def movements(limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c,
            "SELECT * FROM inventory_movements ORDER BY id DESC LIMIT :lim OFFSET :off",
            lim=limit,
            off=offset,
        )
