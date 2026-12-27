"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Input } from "@/components/ui/Input";
import { isApiError } from "@/lib/api/errors";
import { createAddress, deleteAddress, listAddresses, setDefaultAddress, updateAddress } from "@/lib/api/addresses";
import type { DeliveryAddress, DeliveryAddressInput } from "@/lib/api/types";

type AddressDraft = Omit<DeliveryAddressInput, "latitude" | "longitude" | "is_default"> & {
  latitude: string;
  longitude: string;
};
const EMPTY: AddressDraft = {
  label: "Home", recipient_name: "", phone_number: "", house_details: "",
  street_locality: "", city: "", state: "", postal_code: "", country: "India", latitude: "", longitude: "",
};

export function AddressManager() {
  const { getAccessToken } = useAuth();
  const [addresses, setAddresses] = useState<DeliveryAddress[]>([]);
  const [draft, setDraft] = useState<AddressDraft>(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    try {
      setAddresses(await listAddresses(getAccessToken, signal));
      setError(null);
    } catch (err) {
      if (signal?.aborted) return;
      setError(isApiError(err) ? err.userMessage : "Could not load your delivery addresses.");
    }
  }, [getAccessToken]);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.resolve().then(() => {
      if (!controller.signal.aborted) void refresh(controller.signal);
    });
    return () => controller.abort();
  }, [refresh]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true); setError(null); setSuccess(null);
    try {
      const latitude = draft.latitude.trim() ? Number(draft.latitude) : null;
      const longitude = draft.longitude.trim() ? Number(draft.longitude) : null;
      const values = { ...draft, phone_number: draft.phone_number || null, latitude, longitude };
      if (editingId) {
        const updated = await updateAddress(getAccessToken, editingId, values);
        setAddresses((current) => current.map((item) => item.id === updated.id ? updated : item));
      } else {
        const created = await createAddress(getAccessToken, values);
        setAddresses((current) => [...current.filter((item) => !created.is_default || !item.is_default), created]);
      }
      setDraft(EMPTY);
      setEditingId(null);
      setSuccess(editingId ? "Delivery address updated." : "Delivery address saved.");
    } catch (err) {
      setError(isApiError(err) ? err.userMessage : "Could not save this address.");
    } finally { setBusy(false); }
  }

  async function chooseDefault(address: DeliveryAddress) {
    if (busy || address.is_default) return;
    setBusy(true); setError(null); setSuccess(null);
    try {
      await setDefaultAddress(getAccessToken, address.id);
      await refresh();
      setSuccess("Default delivery address updated.");
    } catch (err) {
      setError(isApiError(err) ? err.userMessage : "Could not update your default address.");
    } finally { setBusy(false); }
  }

  async function remove(address: DeliveryAddress) {
    if (busy) return;
    setBusy(true); setError(null); setSuccess(null);
    try {
      await deleteAddress(getAccessToken, address.id);
      setAddresses((current) => current.filter((item) => item.id !== address.id));
      setSuccess("Address removed.");
    } catch (err) {
      setError(isApiError(err) ? err.userMessage : "Could not remove this address.");
    } finally { setBusy(false); }
  }

  const fields: Array<[keyof AddressDraft, string, string?]> = [
    ["label", "Label", "Home"], ["recipient_name", "Recipient name"], ["phone_number", "Phone number (optional)", "+91 9876543210"],
    ["house_details", "House / building"], ["street_locality", "Street / locality"], ["city", "City"], ["state", "State"],
    ["postal_code", "PIN code", "560001"],
  ];

  return (
    <section className="space-y-4" aria-labelledby="delivery-addresses-heading">
      <div><h2 id="delivery-addresses-heading" className="font-display text-xl font-bold text-charcoal">Delivery addresses</h2>
        <p className="mt-1 text-sm text-charcoal-muted">India-only delivery addresses use a six-digit PIN code and optional Indian mobile number. Saved addresses stay private to your account; each placed order keeps its own address snapshot.</p></div>
      {error && <Alert variant="error">{error}</Alert>}
      {success && <Alert variant="success">{success}</Alert>}
      <div className="grid gap-3">
        {addresses.map((address) => <Card key={address.id} className="p-4 space-y-3">
          <div className="flex items-start justify-between gap-3"><div>
            <p className="font-semibold text-charcoal">{address.label}{address.is_default ? <span className="ml-2 text-xs text-accent">Default</span> : null}</p>
            <p className="mt-1 text-sm text-charcoal-muted">{address.recipient_name}{address.phone_number ? ` · ${address.phone_number}` : ""}</p>
            <p className="text-sm text-charcoal-muted">{address.house_details}, {address.street_locality}, {address.city}, {address.state} {address.postal_code}, {address.country}</p>
          </div><div className="flex shrink-0 gap-2">
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => {
              setEditingId(address.id);
              setDraft({ label: address.label, recipient_name: address.recipient_name, phone_number: address.phone_number ?? "", house_details: address.house_details, street_locality: address.street_locality, city: address.city, state: address.state, postal_code: address.postal_code, country: address.country, latitude: address.latitude?.toString() ?? "", longitude: address.longitude?.toString() ?? "" });
            }}>Edit</Button>
            {!address.is_default && <Button size="sm" variant="secondary" disabled={busy} onClick={() => void chooseDefault(address)}>Make default</Button>}
            <Button size="sm" variant="danger" disabled={busy} onClick={() => void remove(address)}>Remove</Button>
          </div></div>
        </Card>)}
        {addresses.length === 0 && <Card className="p-4 text-sm text-charcoal-muted">No saved delivery addresses yet.</Card>}
      </div>
      <Card className="p-4 sm:p-5">
        <form onSubmit={(event) => void handleCreate(event)} className="space-y-4">
          <h3 className="font-semibold text-charcoal">{editingId ? "Edit address" : "Add an address"}</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {fields.map(([key, label, placeholder]) => <Input key={key} label={label} name={key} required={key !== "phone_number"}
              value={draft[key] ?? ""} placeholder={placeholder} autoComplete="off"
              onChange={(event) => setDraft((current) => ({ ...current, [key]: event.target.value }))} />)}
            <Input label="Latitude (optional)" name="latitude" inputMode="decimal" placeholder="12.9716" value={draft.latitude}
              onChange={(event) => setDraft((current) => ({ ...current, latitude: event.target.value }))} />
            <Input label="Longitude (optional)" name="longitude" inputMode="decimal" placeholder="77.5946" value={draft.longitude}
              onChange={(event) => setDraft((current) => ({ ...current, longitude: event.target.value }))} />
          </div>
          <p className="text-xs text-charcoal-subtle">Coordinates are optional and used only for a clearly labelled straight-line distance. They do not produce road distance or a live ETA.</p>
          <div className="flex gap-2"><Button type="submit" loading={busy} disabled={busy}>{editingId ? "Save changes" : "Save address"}</Button>
            {editingId && <Button type="button" variant="secondary" disabled={busy} onClick={() => { setEditingId(null); setDraft(EMPTY); }}>Cancel edit</Button>}</div>
        </form>
      </Card>
    </section>
  );
}
