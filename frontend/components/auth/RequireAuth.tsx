"use client";

import { useEffect, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useAuth } from "@/components/auth/AuthProvider";
import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
import { Spinner } from "@/components/ui/Spinner";
import Link from "next/link";

export function RequireAuth({ children }: { children: ReactNode }) {
  const { status, missingConfig } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (status === "unauthenticated") {
      const next = encodeURIComponent(pathname || "/profile");
      router.replace(`/login?next=${next}`);
    }
  }, [status, pathname, router]);

  if (status === "misconfigured") {
    return (
      <div className="mx-auto max-w-lg px-5 py-16">
        <Card className="p-6 sm:p-8 space-y-4">
          <Alert variant="warning" title="Environment configuration needed">
            Set the following public environment variables in{" "}
            <code className="font-mono text-xs bg-warn-border/40 px-1 py-0.5 rounded">
              frontend/.env.local
            </code>{" "}
            and restart the dev server:
            <ul className="mt-2 list-disc pl-5 space-y-1 font-mono text-xs">
              {missingConfig.map((key) => (
                <li key={key}>{key}</li>
              ))}
            </ul>
          </Alert>
          <Link
            href="/"
            className="inline-flex text-sm font-medium text-accent hover:text-accent-hover"
          >
            ← Back to home
          </Link>
        </Card>
      </div>
    );
  }

  if (status === "loading" || status === "unauthenticated") {
    return (
      <div className="flex min-h-[50vh] items-center justify-center px-5">
        <Spinner
          size="md"
          label={status === "unauthenticated" ? "Redirecting to sign in…" : "Checking your session…"}
        />
      </div>
    );
  }

  return <>{children}</>;
}
