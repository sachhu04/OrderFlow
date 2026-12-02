import { useEffect, useState } from "react";
import {
  ArrowLeft,
  Check,
  Grid2X2,
  List,
  Package,
  Plus,
  Search,
  SlidersHorizontal,
  ShoppingBag,
} from "lucide-react";
import { go, money, useData, type Product } from "./api";
import { Feedback, PageTitle, Pager, Photo } from "./ui";

type Add = (p: Product) => void;
export function Catalogue({ add }: { add: Add }) {
  const [search, setSearch] = useState(""),
    [q, setQ] = useState(""),
    [category, setCategory] = useState(""),
    [offset, setOffset] = useState(0);
  const [list, setList] = useState(false),
    [added, setAdded] = useState("");
  useEffect(() => {
    const id = setTimeout(() => {
      setQ(search);
      setOffset(0);
    }, 180);
    return () => clearTimeout(id);
  }, [search]);
  const groups = useData<string[]>("catalog/categories");
  const { data, error } = useData<{ items: Product[]; total: number }>(
    "catalog/products?" +
      new URLSearchParams({ q, category, limit: "24", offset: String(offset) }),
  );
  useEffect(() => {
    const id = setTimeout(() => setAdded(""), 1300);
    return () => clearTimeout(id);
  }, [added]);
  return (
    <>
      <PageTitle
        title="Product catalogue"
        description="Browse workspace supplies and check live availability."
      />
      <div className="toolbar">
        <label className="search">
          <Search size={18} />
          <input
            aria-label="Search products"
            placeholder="Search by product or SKU…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <label className="filter">
          <SlidersHorizontal size={17} />
          <select
            aria-label="Filter category"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setOffset(0);
            }}
          >
            <option value="">All categories</option>
            {groups.data?.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="section-line">
        <div>
          <h2>{category || "All products"}</h2>
          {data && <span className="count">{data.total}</span>}
        </div>
        <div className="toggles">
          <button
            aria-label="Grid view"
            aria-pressed={!list}
            onClick={() => setList(false)}
          >
            <Grid2X2 size={17} />
          </button>
          <button
            aria-label="List view"
            aria-pressed={list}
            onClick={() => setList(true)}
          >
            <List size={18} />
          </button>
        </div>
      </div>
      <Feedback error={error || groups.error} loading={!data && !error} />
      {data?.total === 0 && (
        <div className="empty">
          <Package />
          <h3>No matching products</h3>
          <p>Try another search or category.</p>
        </div>
      )}
      <div className={"products " + (list ? "list" : "")}>
        {data?.items.map((p) => (
          <article className="product" key={p.id}>
            <a className="imagebox" href={"#product/" + p.id}>
              <Photo p={p} />
            </a>
            <div className="product-body">
              <div className="product-meta">
                <span>{p.category}</span>
                <span>{p.sku}</span>
              </div>
              <a className="product-name" href={"#product/" + p.id}>
                {p.name}
              </a>
              <div className={"availability " + (!p.available ? "out" : "")}>
                <i />
                {p.available ? p.available + " available" : "Out of stock"}
              </div>
              <div className="buy">
                <b>{money(p.price)}</b>
                <button
                  disabled={!p.available}
                  aria-label={"Add " + p.name + " to cart"}
                  onClick={() => {
                    add(p);
                    setAdded(p.id);
                  }}
                >
                  {added === p.id ? <Check size={16} /> : <Plus size={16} />}{" "}
                  {added === p.id ? "Added" : "Add"}
                </button>
              </div>
            </div>
          </article>
        ))}
      </div>
      <Pager
        offset={offset}
        more={!!data && offset + 24 < data.total}
        onChange={setOffset}
      />
    </>
  );
}
export function ProductDetail({ id, add }: { id: string; add: Add }) {
  const { data: p, error } = useData<Product>(
    "catalog/products/" + encodeURIComponent(id),
  );
  return (
    <>
      <button className="back" onClick={() => go("catalogue")}>
        <ArrowLeft size={16} />
        Catalogue
      </button>
      <Feedback error={error} loading={!p && !error} />
      {p && (
        <div className="detail panel">
          <div className="imagebox">
            <Photo p={p} />
          </div>
          <div>
            <p className="meta">
              {p.category} · {p.sku}
            </p>
            <PageTitle title={p.name} description={p.description} />
            <p className="detail-price">{money(p.price)}</p>
            <div className="availability">
              <i />
              {p.available} available
            </div>
            <button
              className="primary mt-5"
              disabled={!p.available}
              onClick={() => add(p)}
            >
              <ShoppingBag size={17} />
              Add to cart
            </button>
          </div>
        </div>
      )}
    </>
  );
}
