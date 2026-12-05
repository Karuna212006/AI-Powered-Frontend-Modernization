import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { AuthTokenResponse, OrganizationSummary, UserRead } from "@/types/api";

interface AuthState {
  accessToken: string | null;
  refreshToken: string | null;
  activeOrganizationId: string | null;
  user: UserRead | null;
  organizations: OrganizationSummary[];
  setSession: (payload: AuthTokenResponse) => void;
  setActiveOrganization: (organizationId: string) => void;
  clearSession: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      accessToken: null,
      refreshToken: null,
      activeOrganizationId: null,
      user: null,
      organizations: [],
      setSession: (payload) =>
        set({
          accessToken: payload.access_token,
          refreshToken: payload.refresh_token,
          activeOrganizationId: payload.active_organization_id,
          user: payload.user,
          organizations: payload.organizations,
        }),
      setActiveOrganization: (organizationId) => set({ activeOrganizationId: organizationId }),
      clearSession: () =>
        set({
          accessToken: null,
          refreshToken: null,
          activeOrganizationId: null,
          user: null,
          organizations: [],
        }),
    }),
    {
      name: "eftp-auth-session",
    },
  ),
);
