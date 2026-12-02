import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  BookOpen,
  Box,
  Boxes,
  ChevronRight,
  ClipboardList,
  Grid2X2,
  Layers3,
  LogIn,
  LogOut,
  Menu,
  PanelLeftClose,
  ReceiptText,
  ShoppingBag,
  Store,
  UserRound,
  X,
} from "lucide-react";
import {
  go,
  read,
  useRoute,
  type CartLine,
  type Product,
  type Session,
} from "./api";
import { Catalogue, ProductDetail } from "./catalogue";
import { Auth, Cart, History, Tracking } from "./customer";
import { AdminOrders, Dashboard, Inventory, Ledgers } from "./admin";
import "./style.css";

function App() {
  const route = useRoute(),
    [page, sub] = route.split("/");
  const [session, setSession] = useState<Session | null>(
      read(sessionStorage, "session", null),
    ),
    [cart, setCart] = useState<CartLine[]>(read(localStorage, "cart", []));
  const [mobile, setMobile] = useState(false),
    [toast, setToast] = useState("");
  useEffect(() => {
    localStorage.setItem("cart", JSON.stringify(cart));
  }, [cart]);
  useEffect(() => {
    const fn = () => setSession(read(sessionStorage, "session", null));
    window.addEventListener("identity", fn);
    return () => window.removeEventListener("identity", fn);
  }, []);
  useEffect(() => {
    setMobile(false);
  }, [route]);
  useEffect(() => {
    const id = setTimeout(() => setToast(""), 2200);
    return () => clearTimeout(id);
  }, [toast]);
  const count = cart.reduce((s, l) => s + l.quantity, 0);
  function add(product: Product) {
    setCart((lines) => {
      const found = lines.find((l) => l.product.id === product.id);
      return found
        ? lines.map((l) =>
            l.product.id === product.id
              ? { product, quantity: Math.min(100, l.quantity + 1) }
              : l,
          )
        : [...lines, { product, quantity: 1 }];
    });
    setToast(product.name + " added to cart");
  }
  function update(id: string, n: number) {
    setCart((lines) =>
      lines
        .map((l) => (l.product.id === id ? { ...l, quantity: n } : l))
        .filter((l) => l.quantity > 0),
    );
  }
  function login(s: Session) {
    sessionStorage.setItem("session", JSON.stringify(s));
    setSession(s);
  }
  function logout() {
    sessionStorage.removeItem("session");
    setSession(null);
    go("catalogue");
  }
  const admin = session?.user.role === "admin";
  function nav(path: string, name: string, Icon: typeof Box) {
    const active =
      route === path ||
      (path === "catalogue" && page === "product") ||
      (path === "orders" && page === "order") ||
      (path === "admin/payments" &&
        page === "admin" &&
        ["reservations", "movements", "audit", "events"].includes(sub));
    return (
      <a
        className={"nav-item " + (active ? "active" : "")}
        href={"#" + path}
        aria-current={active ? "page" : undefined}
      >
        <Icon size={19} />
        {name}
        {path === "cart" && count > 0 && <span>{count}</span>}
      </a>
    );
  }
  let body;
  if (page === "catalogue") body = <Catalogue add={add} />;
  else if (page === "product") body = <ProductDetail id={sub} add={add} />;
  else if (page === "cart")
    body = (
      <Cart
        cart={cart}
        update={update}
        clear={() => setCart([])}
        session={session}
      />
    );
  else if (
    page === "login" ||
    (!session && ["orders", "order", "admin"].includes(page))
  )
    body = (
      <Auth
        onLogin={login}
        next={page === "login" ? sub || "catalogue" : route}
      />
    );
  else if (page === "orders") body = <History />;
  else if (page === "order") body = <Tracking id={sub} />;
  else if (page === "admin" && admin)
    body =
      sub === "inventory" ? (
        <Inventory />
      ) : sub === "orders" ? (
        <AdminOrders />
      ) : !sub || sub === "overview" ? (
        <Dashboard />
      ) : (
        <Ledgers key={sub} tab={sub} />
      );
  else
    body = (
      <div className="empty">
        <h2>Page unavailable</h2>
        <a href="#catalogue">Return to catalogue</a>
      </div>
    );
  const crumb =
    (
      {
        catalogue: "Product catalogue",
        product: "Product details",
        cart: "Shopping cart",
        orders: "My orders",
        order: "Order tracking",
        login: "Sign in",
        admin: sub || "Overview",
      } as Record<string, string>
    )[page] || "Workspace";
  return (
    <div className="shell">
      {mobile && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={"sidebar " + (mobile ? "shown" : "")}>
        <a className="brand" href="#catalogue">
          <span>
            <Layers3 size={25} />
          </span>
          OrderFlow
        </a>
        <button
          className="mobile-close"
          aria-label="Close navigation"
          onClick={() => setMobile(false)}
        >
          <PanelLeftClose />
        </button>
        <div className="workspace">
          <span className="workspace-icon">
            <Store size={19} />
          </span>
          <div>
            <b>Supply workspace</b>
            <small>Commerce operations</small>
          </div>
        </div>
        <nav>
          <p>Workspace</p>
          {nav("catalogue", "Catalogue", Grid2X2)}
          {nav("orders", "My orders", ClipboardList)}
          {nav("cart", "Shopping cart", ShoppingBag)}
          {admin && (
            <>
              <p>Administration</p>
              {nav("admin/overview", "Overview", Activity)}
              {nav("admin/inventory", "Inventory", Boxes)}
              {nav("admin/orders", "Order monitor", Layers3)}
              {nav("admin/payments", "Operations ledger", ReceiptText)}
            </>
          )}
        </nav>
        <div className="sidebar-bottom">
          <a href="/api/v1/docs" target="_blank" rel="noreferrer">
            <BookOpen size={17} />
            API documentation
          </a>
          <button onClick={session ? logout : () => go("login")}>
            <span className="avatar">
              <UserRound size={17} />
            </span>
            <span>
              {session ? session.user.email : "Guest account"}
              <small>{session ? "Sign out" : "Sign in to workspace"}</small>
            </span>
            {session ? <LogOut size={15} /> : <LogIn size={15} />}
          </button>
        </div>
      </aside>
      <div className="main-column">
        <header>
          <div className="breadcrumbs">
            <button
              className="menu"
              aria-label="Open navigation"
              onClick={() => setMobile(true)}
            >
              <Menu />
            </button>
            <span>Workspace</span>
            <ChevronRight size={14} />
            <b>{crumb}</b>
          </div>
          <a className="cart-link" href="#cart">
            <ShoppingBag size={17} />
            Cart <span>{count}</span>
          </a>
        </header>
        <main key={page === "admin" ? route : page}>{body}</main>
      </div>
      {toast && (
        <div className="toast" role="status">
          {toast}
          <button onClick={() => go("cart")}>View cart</button>
          <button aria-label="Dismiss" onClick={() => setToast("")}>
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
