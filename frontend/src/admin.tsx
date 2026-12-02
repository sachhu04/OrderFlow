import { useState, type FormEvent } from "react";
import { Activity, Boxes, Coins, Layers, Plus } from "lucide-react";
import { api, date, go, money, useData, type Order, type Product } from "./api";
import { Feedback, PageTitle, Pager, Status } from "./ui";

type Stats = {
  orders: number;
  confirmed: number;
  revenue: number;
  parked: number;
  failed: number;
};
export function Dashboard() {
  const stats = useData<Stats>("admin/stats", 0, 8000),
    health = useData<Record<string, string>>("admin/health", 0, 8000);
  return (
    <>
      <PageTitle
        title="Operations overview"
        description="Monitor order processing and service availability."
      />
      <Feedback
        error={stats.error || health.error}
        loading={!stats.data && !stats.error}
      />
      {stats.data && (
        <div className="stats">
          {[
            [Layers, "Orders received", stats.data.orders],
            [Boxes, "Confirmed orders", stats.data.confirmed],
            [Coins, "Confirmed revenue", money(stats.data.revenue)],
            [Activity, "Parked workflows", stats.data.parked],
          ].map(([icon, title, value]) => {
            const Icon = icon as typeof Layers;
            return (
              <div className="panel stat" key={String(title)}>
                <Icon size={20} />
                <span>{String(title)}</span>
                <strong>{String(value)}</strong>
              </div>
            );
          })}
        </div>
      )}
      <div className="panel">
        <h2>Service health</h2>
        {health.data &&
          Object.entries(health.data).map(([k, v]) => (
            <div className="row" key={k}>
              <b className="capitalize">{k}</b>
              <Status value={v} />
            </div>
          ))}
      </div>
      <AdminOrders compact />
    </>
  );
}
export function AdminOrders({ compact = false }: { compact?: boolean }) {
  const [state, setState] = useState(""),
    [offset, setOffset] = useState(0),
    [n, refresh] = useState(0),
    [err, setErr] = useState("");
  const { data, error } = useData<Order[]>(
    "admin/orders?" +
      new URLSearchParams({
        state,
        offset: String(offset),
        limit: compact ? "5" : "24",
      }),
    n,
    8000,
  );
  async function retry(id: string) {
    try {
      await api("admin/orders/" + id + "/retry", "POST");
      refresh(n + 1);
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <>
      {compact ? (
        <div className="section-line">
          <h2>Recent orders</h2>
          <a href="#admin/orders">View all</a>
        </div>
      ) : (
        <>
          <PageTitle
            title="Order monitor"
            description="Inspect state transitions, failed orders and recovery attempts."
          />
          <label className="filter">
            Status
            <select
              value={state}
              onChange={(e) => {
                setState(e.target.value);
                setOffset(0);
              }}
            >
              {[
                "",
                "PENDING",
                "PAYMENT_UNCERTAIN",
                "CONFIRMED",
                "FAILED",
                "CANCELLED",
                "REFUND_PENDING",
                "REFUNDED",
              ].map((s) => (
                <option key={s} value={s}>
                  {s || "All states"}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      <Feedback error={err || error} loading={!data && !error} />
      {data && (
        <div className="panel table-wrap">
          <table>
            <thead>
              <tr>
                {["Order", "Customer", "Total", "Status", "Recovery"].map(
                  (x) => (
                    <th scope="col" key={x}>{x}</th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {data.map((o) => (
                <tr key={o.id}>
                  <td>
                    <a href={"#order/" + o.id}>{o.id.slice(0, 8)}</a>
                  </td>
                  <td>{o.email}</td>
                  <td>{money(o.total)}</td>
                  <td>
                    <Status value={o.state} />
                  </td>
                  <td>
                    {o.parked ? (
                      <button onClick={() => retry(o.id)}>
                        Retry workflow
                      </button>
                    ) : (
                      o.last_error || "—"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.length && <p className="empty">No orders match this view.</p>}
        </div>
      )}
      {!compact && (
        <Pager
          offset={offset}
          more={data?.length === 24}
          onChange={setOffset}
        />
      )}
    </>
  );
}
const blank = {
  id: "",
  sku: "",
  name: "",
  category: "",
  description: "",
  image: "",
  price: 0,
  active: true,
  available: 0,
};
function ProductForm({
  product,
  onClose,
  onSave,
}: {
  product: Product;
  onClose: () => void;
  onSave: () => void;
}) {
  const [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    const data = {
      name: f.get("name"),
      sku: f.get("sku"),
      category: f.get("category"),
      description: f.get("description"),
      image: product.image,
      price: Math.round(Number(f.get("price")) * 100),
      active: f.has("active"),
    };
    try {
      await api(
        "admin/products" + (product.id ? "/" + product.id : ""),
        product.id ? "PUT" : "POST",
        data,
      );
      onSave();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="panel editor">
      <h2>{product.id ? "Edit product" : "New product"}</h2>
      <form onSubmit={submit}>
        {(["name", "sku", "category", "description"] as const).map((k) => (
          <label key={k}>
            {k === "sku" ? "SKU" : k}
            <input name={k} defaultValue={product[k]} required />
          </label>
        ))}
        <label>
          Price (USD)
          <input
            type="number"
            name="price"
            min=".01"
            step=".01"
            defaultValue={product.price / 100}
            required
          />
        </label>
        <label className="checkbox">
          <input
            name="active"
            type="checkbox"
            defaultChecked={product.active}
          />
          Active in catalogue
        </label>
        <Feedback error={err} />
        <div className="actions">
          <button type="button" onClick={onClose}>
            Close
          </button>
          <button className="primary" disabled={busy}>
            Save product
          </button>
        </div>
      </form>
    </div>
  );
}
export function Inventory() {
  const [n, refresh] = useState(0),
    [offset, setOffset] = useState(0),
    [edit, setEdit] = useState<Product | null>(null),
    [adjust, setAdjust] = useState<Product | null>(null),
    [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  const { data, error } = useData<{ items: Product[]; total: number }>(
    "admin/products?limit=24&offset=" + offset,
    n,
  );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setErr("");
    try {
      await api("admin/products/" + adjust?.id + "/adjust", "POST", {
        delta: Number(f.get("delta")),
        reason: f.get("reason"),
      });
      setAdjust(null);
      refresh(n + 1);
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        title="Inventory"
        description="Manage catalogue listings, available units and stock adjustments."
      />
      <div className="section-line">
        <h2>Product management</h2>
        <button
          className="primary"
          onClick={() => {
            setEdit(blank);
            setAdjust(null);
          }}
        >
          <Plus size={16} />
          New product
        </button>
      </div>
      {edit && (
        <ProductForm
          key={edit.id}
          product={edit}
          onClose={() => setEdit(null)}
          onSave={() => {
            setEdit(null);
            refresh(n + 1);
          }}
        />
      )}
      {adjust && (
        <form className="panel editor" onSubmit={submit}>
          <h2>Adjust {adjust.name}</h2>
          <label>
            Quantity change
            <input name="delta" type="number" required />
          </label>
          <label>
            Reason
            <input name="reason" required minLength={2} />
          </label>
          <div className="actions">
            <button type="button" onClick={() => setAdjust(null)}>
              Close
            </button>
            <button disabled={busy} className="primary">
              Apply adjustment
            </button>
          </div>
        </form>
      )}
      <Feedback error={err || error} loading={!data && !error} />
      <div className="panel table-wrap">
        <table>
          <thead>
            <tr>
              {[
                "Product",
                "Price",
                "Available",
                "Reserved",
                "Listing",
                "Actions",
              ].map((t) => (
                <th scope="col" key={t}>{t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data?.items.map((p) => (
              <tr key={p.id}>
                <td>
                  <b>{p.name}</b>
                  <small>{p.sku}</small>
                </td>
                <td>{money(p.price)}</td>
                <td>{p.available}</td>
                <td>{p.reserved}</td>
                <td>
                  <Status value={p.active ? "active" : "inactive"} />
                </td>
                <td>
                  <div className="actions">
                    <button
                      onClick={() => {
                        setAdjust(null);
                        setEdit(p);
                      }}
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => {
                        setEdit(null);
                        setAdjust(p);
                      }}
                    >
                      Adjust
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pager
        offset={offset}
        more={!!data && offset + 24 < data.total}
        onChange={setOffset}
      />
    </>
  );
}
const columns: Record<string, string[]> = {
  payments: ["order_id", "amount", "status", "refund_status", "callback_failures", "created_at"],
  reservations: ["order_id", "state", "expires_at"],
  events: ["order_id", "deliveries", "parked", "last_error", "due_at"],
  movements: [
    "product_id",
    "kind",
    "available_delta",
    "reserved_delta",
    "reason",
    "actor",
    "created_at",
  ],
  audit: ["actor", "action", "resource", "created_at"],
};
export function Ledgers({ tab }: { tab: string }) {
  const [offset, setOffset] = useState(0);
  const { data, error } = useData<
    Record<string, string | number | boolean | null>[]
  >("admin/" + tab + "?limit=24&offset=" + offset);
  const fields = columns[tab] || columns.payments;
  return (
    <>
      <PageTitle
        title="Operations ledger"
        description="Inspect payment transactions, reservations, inventory movements and workflow events."
      />
      <div className="tabs">
        {Object.keys(columns).map((t) => (
          <button
            className={tab === t ? "selected" : ""}
            key={t}
            onClick={() => go("admin/" + t)}
          >
            {t}
          </button>
        ))}
      </div>
      <Feedback error={error} loading={!data && !error} />
      {data && (
        <div className="panel table-wrap">
          <table>
            <thead>
              <tr>
                {fields.map((c) => (
                  <th scope="col" key={c}>{c.replaceAll("_", " ")}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.map((r, i) => (
                <tr key={i}>
                  {fields.map((k) => (
                    <td key={k}>
                      {k === "order_id" ? (
                        <a href={"#order/" + r[k]}>
                          {String(r[k]).slice(0, 8)}
                        </a>
                      ) : k === "amount" ? (
                        money(Number(r[k]))
                      ) : k.endsWith("_at") ? (
                        date(String(r[k]))
                      ) : (
                        String(r[k] ?? "—")
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {!data.length && (
            <div className="empty">No records in this view.</div>
          )}
        </div>
      )}
      <Pager offset={offset} more={data?.length === 24} onChange={setOffset} />
    </>
  );
}
