"use client";

import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { ApiError, apiRequest } from "@/lib/api";
import type {
  AuthResponse,
  CostBasis,
  DemoSessionResponse,
  DemoWorkspaceKey,
  MeResponse,
  MembershipSummary,
  UserProfile,
} from "@/lib/types";

const ORG_PREF_KEY = "cp_active_org_id";

interface AuthContextValue {
  user: UserProfile | null;
  memberships: MembershipSummary[];
  activeOrgId: string | null;
  activeRole: string | null;
  activeCurrency: string;
  permissions: string[];
  accessToken: string | null;
  costBasis: CostBasis;
  isDemo: boolean;
  demoProfileKey: string | null;
  sessionExpired: boolean;
  isLoading: boolean;
  setCostBasis: (basis: CostBasis) => void;
  clearSessionExpired: () => void;
  selectOrganization: (orgId: string) => Promise<void>;
  refreshSessionProfile: () => Promise<void>;
  login: (email: string, password: string) => Promise<AuthResponse>;
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    organization_name: string;
    scale_tier: "startup" | "growth" | "enterprise";
    reporting_currency: string;
  }) => Promise<AuthResponse>;
  launchDemoWorkspace: (workspaceKey: DemoWorkspaceKey) => Promise<DemoSessionResponse>;
  logout: () => Promise<void>;
  hasPermission: (code: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

function getSavedOrgPreference(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(ORG_PREF_KEY);
}

function setSavedOrgPreference(orgId: string | null): void {
  if (typeof window === "undefined") return;
  if (orgId) {
    window.sessionStorage.setItem(ORG_PREF_KEY, orgId);
  } else {
    window.sessionStorage.removeItem(ORG_PREF_KEY);
  }
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [memberships, setMemberships] = useState<MembershipSummary[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string | null>(null);
  const [activeRole, setActiveRole] = useState<string | null>(null);
  const [permissions, setPermissions] = useState<string[]>([]);
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [costBasis, setCostBasis] = useState<CostBasis>("effective");
  const [isDemo, setIsDemo] = useState(false);
  const [demoProfileKey, setDemoProfileKey] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [isLoading, setIsLoading] = useState(true);

  const clearClientState = useCallback(() => {
    setSavedOrgPreference(null);
    setAccessToken(null);
    setUser(null);
    setMemberships([]);
    setActiveOrgId(null);
    setActiveRole(null);
    setPermissions([]);
    setIsDemo(false);
    setDemoProfileKey(null);
  }, []);

  const loadMe = useCallback(async (preferredOrgId?: string | null) => {
    const me = await apiRequest<MeResponse>("/api/v1/auth/me", {
      organizationId: preferredOrgId || undefined,
    });
    setUser(me.user);
    setMemberships(me.memberships);
    setActiveOrgId(me.active_organization_id);
    setActiveRole(me.active_role);
    setPermissions(me.permissions);
    setAccessToken("cookie-session");
    const demoMode = Boolean(me.is_demo || me.user.is_demo_user);
    setIsDemo(demoMode);
    setDemoProfileKey(me.demo_profile_key ?? null);
    setSessionExpired(false);
    setSavedOrgPreference(me.active_organization_id);
  }, []);

  const bootstrapAuth = useCallback(async () => {
    const preferredOrg = getSavedOrgPreference();
    try {
      await loadMe(preferredOrg);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401 && preferredOrg) {
        setSessionExpired(true);
      }
      clearClientState();
    } finally {
      setIsLoading(false);
    }
  }, [clearClientState, loadMe]);

  useEffect(() => {
    void bootstrapAuth();
  }, [bootstrapAuth]);

  const applyAuthResponse = useCallback(
    async (res: AuthResponse) => {
      if (res.active_organization_id) {
        setSavedOrgPreference(res.active_organization_id);
      }
      await loadMe(res.active_organization_id);
    },
    [loadMe]
  );

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await apiRequest<AuthResponse>("/api/v1/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      await applyAuthResponse(res);
      return res;
    },
    [applyAuthResponse]
  );

  const register = useCallback(
    async (payload: {
      email: string;
      password: string;
      full_name: string;
      organization_name: string;
      scale_tier: "startup" | "growth" | "enterprise";
      reporting_currency: string;
    }) => {
      const res = await apiRequest<AuthResponse>("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      await applyAuthResponse(res);
      return res;
    },
    [applyAuthResponse]
  );

  const launchDemoWorkspace = useCallback(
    async (workspaceKey: DemoWorkspaceKey) => {
      const res = await apiRequest<DemoSessionResponse>("/api/v1/demo/session", {
        method: "POST",
        body: JSON.stringify({ workspace_key: workspaceKey }),
      });
      await applyAuthResponse(res);
      return res;
    },
    [applyAuthResponse]
  );

  const logout = useCallback(async () => {
    try {
      await apiRequest<void>("/api/v1/auth/logout", {
        method: "POST",
        organizationId: activeOrgId,
        body: JSON.stringify({}),
      });
    } catch {
      // Clear client session state even if session cookie was already expired
    }
    clearClientState();
  }, [activeOrgId, clearClientState]);

  const selectOrganization = useCallback(
    async (orgId: string) => {
      if (!user) return;
      await loadMe(orgId);
    },
    [loadMe, user]
  );

  const refreshSessionProfile = useCallback(async () => {
    if (!user) return;
    await loadMe(activeOrgId);
  }, [activeOrgId, loadMe, user]);

  const hasPermission = useCallback(
    (code: string) => permissions.includes(code),
    [permissions]
  );

  const activeMembership = memberships.find((m) => m.organization_id === activeOrgId);
  const activeCurrency = activeMembership?.reporting_currency || "USD";

  return (
    <AuthContext.Provider
      value={{
        user,
        memberships,
        activeOrgId,
        activeRole,
        activeCurrency,
        permissions,
        accessToken,
        costBasis,
        isDemo,
        demoProfileKey,
        sessionExpired,
        isLoading,
        setCostBasis,
        clearSessionExpired: () => setSessionExpired(false),
        selectOrganization,
        refreshSessionProfile,
        login,
        register,
        launchDemoWorkspace,
        logout,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }
  return ctx;
}
