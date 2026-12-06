import { useEffect, useState } from "react";
import { useAuthStore } from "@/stores/authStore";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export function ArtifactImage({ objectKey, alt }: { objectKey: string; alt: string }) {
  const [src, setSrc] = useState<string | null>(null);
  const { accessToken, activeOrganizationId } = useAuthStore();

  useEffect(() => {
    const isJsdom = typeof navigator !== "undefined" && navigator.userAgent.toLowerCase().includes("jsdom");
    if (isJsdom) return;

    let active = true;
    let objectUrl: string | null = null;

    const headers: Record<string, string> = {};
    if (accessToken) headers.Authorization = `Bearer ${accessToken}`;
    if (activeOrganizationId) headers["X-Organization-Id"] = activeOrganizationId;

    fetch(`${API_BASE}/artifacts/content?key=${encodeURIComponent(objectKey)}`, { headers })
      .then((res) => (res.ok ? res.blob() : null))
      .then((blob) => {
        if (!active || !blob) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {});

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [objectKey, accessToken, activeOrganizationId]);

  if (!src) {
    return (
      <div className="flex h-40 items-center justify-center rounded border border-border bg-surface-subtle font-mono text-[11px] text-ink-muted">
        {alt} ({objectKey.split("/").pop()})
      </div>
    );
  }

  return <img src={src} alt={alt} className="w-full rounded border border-border object-contain" />;
}
