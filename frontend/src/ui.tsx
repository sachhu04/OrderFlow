import { Box, LoaderCircle, TriangleAlert } from "lucide-react";
import { label, type Product } from "./api";
export function Status({ value }: { value: string }) {
  return (
    <span className={"status " + value.toLowerCase()}>{label(value)}</span>
  );
}
export function Feedback({
  error,
  loading,
}: {
  error?: string;
  loading?: boolean;
}) {
  if (error)
    return (
      <div role="alert" className="notice error">
        <TriangleAlert size={18} />
        {error}
      </div>
    );
  if (loading)
    return (
      <div role="status" className="notice">
        <LoaderCircle className="spin" size={18} />
        Loading…
      </div>
    );
  return null;
}
export function Photo({ p }: { p: Product }) {
  return p.image ? (
    <img className="photo" src={p.image} alt={p.name} />
  ) : (
    <div className="placeholder">
      <Box size={48} />
    </div>
  );
}
export function PageTitle({
  title,
  description,
}: {
  title: string;
  description?: string;
}) {
  return (
    <div className="page-title">
      <h1>{title}</h1>
      {description && <p>{description}</p>}
    </div>
  );
}
export function Pager({
  offset,
  more,
  onChange,
}: {
  offset: number;
  more: boolean;
  onChange: (n: number) => void;
}) {
  if (!offset && !more) return null;
  return (
    <div className="pager">
      <button disabled={!offset} onClick={() => onChange(offset - 24)}>
        Previous
      </button>
      <span>Page {offset / 24 + 1}</span>
      <button disabled={!more} onClick={() => onChange(offset + 24)}>
        Next
      </button>
    </div>
  );
}
