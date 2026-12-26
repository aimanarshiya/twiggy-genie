import type { Metadata } from "next";
import { RequireAuth } from "@/components/auth/RequireAuth";
import { OrdersView } from "@/components/orders/OrdersView";

export const metadata: Metadata = {
  title: "Orders — Twiggy Genie",
  description: "View order history, status events, and cancel eligible orders.",
};

export default function OrdersPage() {
  return (
    <RequireAuth>
      <OrdersView />
    </RequireAuth>
  );
}
