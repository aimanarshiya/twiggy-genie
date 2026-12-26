"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "@/components/auth/AuthProvider";
import {
  addToCart,
  clearCart as clearCartApi,
  getCart,
  removeCartItem,
  updateCartItem,
} from "@/lib/api/cart";
import { isApiError, type ApiError } from "@/lib/api/errors";
import type { AddToCartRequest, CartViewResponse } from "@/lib/api/types";

export type CartLoadStatus = "idle" | "loading" | "ready" | "error";

export interface CartContextValue {
  status: CartLoadStatus;
  cart: CartViewResponse | null;
  error: ApiError | null;
  itemCount: number;
  isMutating: boolean;
  refreshCart: () => Promise<CartViewResponse | null>;
  addItem: (payload: AddToCartRequest) => Promise<CartViewResponse>;
  updateItem: (dishId: string, quantity: number) => Promise<CartViewResponse>;
  removeItem: (dishId: string) => Promise<CartViewResponse>;
  clearCart: () => Promise<CartViewResponse>;
  clearError: () => void;
}

const CartContext = createContext<CartContextValue | null>(null);

function countCartItems(cart: CartViewResponse | null): number {
  if (!cart || !cart.items.length) return 0;
  return cart.items.reduce((sum, item) => sum + item.quantity, 0);
}

/**
 * Shared client cart state backed strictly by the authoritative backend API.
 * Must be mounted inside AuthProvider.
 *
 * Isolation guarantees:
 * - Resets immediately when the customer signs out or switches accounts.
 * - Uses monotonic request sequence + active user ID guards so stale async
 *   responses can never overwrite a newer session's cart state.
 * - Never auto-clears the cart on CROSS_RESTAURANT_CART conflicts.
 * - Never computes authoritative prices or eligibility on the client.
 */
export function CartProvider({ children }: { children: ReactNode }) {
  const { status: authStatus, user, getAccessToken } = useAuth();
  const activeUserId = authStatus === "authenticated" ? (user?.id ?? null) : null;

  const [status, setStatus] = useState<CartLoadStatus>("idle");
  const [cart, setCart] = useState<CartViewResponse | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [mutatingCount, setMutatingCount] = useState(0);

  const requestSeqRef = useRef(0);
  const activeUserIdRef = useRef<string | null>(activeUserId);

  useEffect(() => {
    activeUserIdRef.current = activeUserId;
    requestSeqRef.current += 1;

    if (!activeUserId) {
      // Defer state resets through a resolved microtask to avoid synchronous setState in effect.
      let active = true;
      void Promise.resolve().then(() => {
        if (!active) return;
        setCart(null);
        setError(null);
        setStatus("idle");
        setMutatingCount(0);
      });
      return () => {
        active = false;
      };
    }

    const controller = new AbortController();
    const requestSeq = requestSeqRef.current;
    const targetUserId = activeUserId;

    void Promise.resolve().then(() => {
      if (controller.signal.aborted) return;
      if (activeUserIdRef.current !== targetUserId || requestSeqRef.current !== requestSeq) {
        return;
      }
      setCart(null);
      setError(null);
      setStatus("loading");
    });

    getCart(getAccessToken, controller.signal)
      .then((nextCart) => {
        if (controller.signal.aborted) return;
        if (activeUserIdRef.current !== targetUserId || requestSeqRef.current !== requestSeq) {
          return;
        }
        setCart(nextCart);
        setError(null);
        setStatus("ready");
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        if (err instanceof DOMException && err.name === "AbortError") return;
        if (activeUserIdRef.current !== targetUserId || requestSeqRef.current !== requestSeq) {
          return;
        }
        setCart(null);
        setError(isApiError(err) ? err : null);
        setStatus("error");
      });

    return () => {
      controller.abort();
    };
  }, [activeUserId, getAccessToken]);

  const refreshCart = useCallback(async (): Promise<CartViewResponse | null> => {
    const targetUserId = activeUserIdRef.current;
    if (!targetUserId) {
      setCart(null);
      setError(null);
      setStatus("idle");
      return null;
    }

    const requestSeq = ++requestSeqRef.current;
    setStatus("loading");
    setError(null);

    try {
      const nextCart = await getCart(getAccessToken);
      if (activeUserIdRef.current !== targetUserId || requestSeqRef.current !== requestSeq) {
        return null;
      }
      setCart(nextCart);
      setStatus("ready");
      return nextCart;
    } catch (err) {
      if (activeUserIdRef.current !== targetUserId || requestSeqRef.current !== requestSeq) {
        return null;
      }
      if (isApiError(err)) {
        setError(err);
      }
      setStatus("error");
      return null;
    }
  }, [getAccessToken]);

  const runMutation = useCallback(
    async (operation: () => Promise<CartViewResponse>): Promise<CartViewResponse> => {
      const targetUserId = activeUserIdRef.current;
      const requestSeq = ++requestSeqRef.current;
      setMutatingCount((count) => count + 1);
      setError(null);

      try {
        const nextCart = await operation();
        if (activeUserIdRef.current === targetUserId && requestSeqRef.current === requestSeq) {
          setCart((prev) => {
            if (prev && prev.cart_id && nextCart.cart_id === prev.cart_id && nextCart.version < prev.version) {
              return prev;
            }
            return nextCart;
          });
          setStatus("ready");
        }
        return nextCart;
      } catch (err) {
        if (
          activeUserIdRef.current === targetUserId
          && requestSeqRef.current === requestSeq
          && isApiError(err)
        ) {
          setError(err);
        }
        throw err;
      } finally {
        setMutatingCount((count) => Math.max(0, count - 1));
      }
    },
    [],
  );

  const addItem = useCallback(
    (payload: AddToCartRequest) => runMutation(() => addToCart(getAccessToken, payload)),
    [getAccessToken, runMutation],
  );

  const updateItem = useCallback(
    (dishId: string, quantity: number) =>
      runMutation(() => updateCartItem(getAccessToken, dishId, { quantity })),
    [getAccessToken, runMutation],
  );

  const removeItem = useCallback(
    (dishId: string) => runMutation(() => removeCartItem(getAccessToken, dishId)),
    [getAccessToken, runMutation],
  );

  const clearCart = useCallback(
    () => runMutation(() => clearCartApi(getAccessToken)),
    [getAccessToken, runMutation],
  );

  const clearError = useCallback(() => {
    setError(null);
  }, []);

  const itemCount = useMemo(() => countCartItems(cart), [cart]);

  const value = useMemo<CartContextValue>(
    () => ({
      status,
      cart,
      error,
      itemCount,
      isMutating: mutatingCount > 0,
      refreshCart,
      addItem,
      updateItem,
      removeItem,
      clearCart,
      clearError,
    }),
    [
      status,
      cart,
      error,
      itemCount,
      mutatingCount,
      refreshCart,
      addItem,
      updateItem,
      removeItem,
      clearCart,
      clearError,
    ],
  );

  return <CartContext.Provider value={value}>{children}</CartContext.Provider>;
}

export function useCart(): CartContextValue {
  const ctx = useContext(CartContext);
  if (!ctx) {
    throw new Error("useCart must be used within a CartProvider.");
  }
  return ctx;
}
