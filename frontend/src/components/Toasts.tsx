import { useEffect } from "react";
import { useUiStore } from "../app/store";

function Toast({ id, message }: { id: number; message: string }) {
  useEffect(() => {
    const timer = setTimeout(() => useUiStore.getState().dismiss(id), 6000);
    return () => clearTimeout(timer);
  }, [id]);
  return (
    <div className="toast" role="status">
      {message}
      <button
        type="button"
        aria-label="Dismiss notification"
        onClick={() => useUiStore.getState().dismiss(id)}
      >
        ×
      </button>
    </div>
  );
}
export function Toasts() {
  const toasts = useUiStore((state) => state.toasts);
  return (
    <div className="toasts">
      {toasts.map((toast) => (
        <Toast key={toast.id} {...toast} />
      ))}
    </div>
  );
}
