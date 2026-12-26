import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthCallbackClient } from "@/components/auth/AuthCallbackClient";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";

export const metadata: Metadata = {
  title: "Signing you in",
};

export default function AuthCallbackPage() {
  return (
    <div className="mx-auto max-w-md px-5 py-16 sm:py-24">
      <Suspense
        fallback={
          <Card className="p-8 flex items-center justify-center min-h-[200px]">
            <Spinner size="md" className="text-accent" label="Preparing sign-in…" />
          </Card>
        }
      >
        <AuthCallbackClient />
      </Suspense>
    </div>
  );
}
