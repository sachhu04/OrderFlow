import { useState, type FormEvent } from "react";
import { Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
import {
  api,
  date,
  go,
  label,
  money,
  read,
  useData,
  type CartLine,
  type Detail,
  type Order,
  type Session,
} from "./api";
import { Feedback, PageTitle, Pager, Photo, Status } from "./ui";

export function Auth({
  onLogin,
  next,
}: {
  onLogin: (s: Session) => void;
  next: string;
}) {
  const [register, setRegister] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const data = Object.fromEntries(new FormData(e.currentTarget));
    try {
      onLogin(
        await api<Session>(
          "auth/" + (register ? "register" : "login"),
          "POST",
          data,
        ),
      );
      go(next);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth panel">
      <PageTitle
        title={register ? "Create an account" : "Sign in"}
        description="Access your orders and workspace."
      />
      <form onSubmit={submit}>
        <label>
          Email
          <input name="email" type="email" autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            minLength={10}
            maxLength={128}
            autoComplete={register ? "new-password" : "current-password"}
            required
          />
        </label>
        {register && <small>Use 10 or more characters.</small>}
        <Feedback error={error} />
        <button className="primary" disabled={busy}>
          {register ? "Create account" : "Sign in"}
        </button>
      </form>
      <button
        className="link"
        onClick={() => {
          setRegister(!register);
          setError("");
        }}
      >
        {register ? "Already registered? Sign in" : "Create an account"}
      </button>
    </div>
  );
}
export function Cart({
  cart,
  update,
  clear,
  session,
}: {
  cart: CartLine[];
  update: (id: string, n: number) => void;
  clear: () => void;
  session: Session | null;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [scenario, setScenario] = useState("success");
  const config = useData<{ simulation_controls: boolean }>("config");
  const sum = cart.reduce((n, l) => n + l.product.price * l.quantity, 0);
  async function place() {
    if (!session) {
      go("login/cart");
      return;
    }
    setBusy(true);
    setError("");
    const body = {
      items: cart
        .map((l) => ({ product_id: l.product.id, quantity: l.quantity }))
        .sort((a, b) => a.product_id.localeCompare(b.product_id)),
      scenario,
    };
    const signature = JSON.stringify([session.user.id, body]),
      previous = read<{ signature: string; key: string } | null>(
        localStorage,
        "checkout",
        null,
      );
    try {
      const key = previous?.signature === signature
        ? previous.key
        : Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join("");
      localStorage.setItem("checkout", JSON.stringify({ signature, key }));
      const placed = await api<{ id: string }>("orders", "POST", body, key);
      clear();
      localStorage.removeItem("checkout");
      go("order/" + placed.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <PageTitle
        title="Shopping cart"
        description="Review quantities before submitting your order."
      />
      {!cart.length ? (
        <div className="empty">
          <ShoppingBag />
          <h3>Your cart is empty</h3>
          <a href="#catalogue">Browse catalogue</a>
        </div>
      ) : (
        <div className="checkout">
          <div className="panel">
            {cart.map((l) => (
              <div className="cart-row" key={l.product.id}>
                <div className="thumb">
                  <Photo p={l.product} />
                </div>
                <div className="grow">
                  <b>{l.product.name}</b>
                  <small>{money(l.product.price)} each</small>
                </div>
                <div className="quantity">
                  <button
                    aria-label="Decrease quantity"
                    onClick={() => update(l.product.id, l.quantity - 1)}
                  >
                    <Minus size={14} />
                  </button>
                  {l.quantity}
                  <button
                    aria-label="Increase quantity"
                    disabled={l.quantity >= 100}
                    onClick={() => update(l.product.id, l.quantity + 1)}
                  >
                    <Plus size={14} />
                  </button>
                </div>
                <button
                  aria-label="Remove product"
                  onClick={() => update(l.product.id, 0)}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
          </div>
          <aside className="panel summary">
            <h2>Order summary</h2>
            <div>
              <span>Estimated total</span>
              <b>{money(sum)}</b>
            </div>
            <p>
              Final prices and availability are checked at checkout. Payment is
              simulated.
            </p>
            {config.data?.simulation_controls && (
              <label>
                Payment scenario
                <select
                  value={scenario}
                  onChange={(e) => setScenario(e.target.value)}
                >
                  {[
                    "success",
                    "decline",
                    "delayed",
                    "timeout",
                    "lost_response",
                    "duplicate_callback",
                    "refund_failure",
                  ].map((s) => (
                    <option key={s} value={s}>
                      {label(s)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <Feedback error={error} />
            <button className="primary" disabled={busy} onClick={place}>
              {busy
                ? "Submitting…"
                : session
                  ? "Place order"
                  : "Sign in to check out"}
            </button>
          </aside>
        </div>
      )}
    </>
  );
}
export function History() {
  const [offset, setOffset] = useState(0);
  const { data, error } = useData<Order[]>("orders?limit=24&offset=" + offset);
  return (
    <>
      <PageTitle
        title="My orders"
        description="Track purchases and review their processing history."
      />
      <Feedback error={error} loading={!data && !error} />
      {data && !data.length && (
        <div className="empty">
          <ShoppingBag />
          <h3>No orders here yet</h3>
          <a href="#catalogue">Browse catalogue</a>
        </div>
      )}
      {!!data?.length && (
        <div className="panel table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Order</th>
                <th scope="col">Submitted</th>
                <th scope="col">Total</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>
              {data.map((o) => (
                <tr key={o.id}>
                  <td>
                    <a href={"#order/" + o.id}>{o.id.slice(0, 8)}</a>
                  </td>
                  <td>{date(o.created_at)}</td>
                  <td>{money(o.total)}</td>
                  <td>
                    <Status value={o.state} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager offset={offset} more={data?.length === 24} onChange={setOffset} />
    </>
  );
}
export function Tracking({ id }: { id: string }) {
  const [n, refresh] = useState(0),
    [err, setErr] = useState("");
  const { data, error } = useData<Detail>(
    "orders/" + encodeURIComponent(id),
    n,
    2000,
  );
  async function cancel() {
    try {
      await api("orders/" + id + "/cancel", "POST");
      refresh(n + 1);
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <>
      <PageTitle
        title={"Order " + id.slice(0, 8)}
        description="Order details and live processing history."
      />
      <Feedback error={err || error} loading={!data && !error} />
      {data && (
        <div className="checkout">
          <div className="panel">
            <div className="panel-head">
              <h2>Order items</h2>
              <Status value={data.state} />
            </div>
            {data.items.map((i) => (
              <div className="row" key={i.product_id}>
                <b>{i.name}</b>
                <span>
                  {i.quantity} × {money(i.price)}
                </span>
              </div>
            ))}
            <div className="row">
              <b>Total</b>
              <strong>{money(data.total)}</strong>
            </div>
            {["PENDING", "INVENTORY_RESERVED"].includes(data.state) && (
              <button onClick={cancel}>Cancel order</button>
            )}
          </div>
          <div className="panel">
            <h2>Timeline</h2>
            <ol className="timeline">
              {data.history.map((h, i) => (
                <li key={i}>
                  <b>{label(h.state)}</b>
                  <p>{h.reason}</p>
                  <small>{date(h.created_at)}</small>
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
    </>
  );
}
