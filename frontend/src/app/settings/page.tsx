"use client";

import React, { useCallback, useEffect, useState } from "react";
import { KeyRound, Shield, Trash2, UserPlus } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { LoadingState } from "@/components/states/LoadingState";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  AuditLogListResponse,
  ConnectionOut,
  MemberOut,
  OrganizationOut,
} from "@/lib/types";

export default function SettingsPage() {
  const { user, accessToken, activeOrgId, isDemo, hasPermission, refreshSessionProfile } = useAuth();

  const [org, setOrg] = useState<OrganizationOut | null>(null);
  const [members, setMembers] = useState<MemberOut[]>([]);
  const [connections, setConnections] = useState<ConnectionOut[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Forms
  const [orgName, setOrgName] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"admin" | "analyst" | "viewer">("analyst");
  const [connName, setConnName] = useState("");
  const [connProvider, setConnProvider] = useState<"aws" | "azure" | "gcp" | "manual">("manual");
  const [connMode, setConnMode] = useState<"upload_only" | "aws_iam_role">("upload_only");
  const [awsRoleArn, setAwsRoleArn] = useState("");

  const loadData = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const orgData = await apiRequest<OrganizationOut>("/api/v1/organizations/current", {
        accessToken,
        organizationId: activeOrgId,
      });
      setOrg(orgData);
      setOrgName(orgData.name);

      if (hasPermission("members:read")) {
        setMembers(
          await apiRequest<MemberOut[]>("/api/v1/organizations/members", {
            accessToken,
            organizationId: activeOrgId,
          })
        );
      } else {
        setMembers([]);
      }

      if (hasPermission("connectors:read")) {
        setConnections(
          await apiRequest<ConnectionOut[]>("/api/v1/connections", {
            accessToken,
            organizationId: activeOrgId,
          })
        );
      } else {
        setConnections([]);
      }

      if (hasPermission("audit:read")) {
        setAuditLogs(
          await apiRequest<AuditLogListResponse>("/api/v1/audit-logs?limit=20", {
            accessToken,
            organizationId: activeOrgId,
          })
        );
      } else {
        setAuditLogs(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load organization settings.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, hasPermission]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleRenameOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrgId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<OrganizationOut>("/api/v1/organizations/current", {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ name: orgName }),
      });
      await refreshSessionProfile();
      await loadData();
      setSuccessMsg("Organization profile updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update organization.");
    } finally {
      setSaving(false);
    }
  };

  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrgId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<MemberOut>("/api/v1/organizations/members", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ email: inviteEmail, role_name: inviteRole }),
      });
      setInviteEmail("");
      await loadData();
      setSuccessMsg("Organization member added.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to add member.");
    } finally {
      setSaving(false);
    }
  };

  const handleRoleChange = async (
    targetUserId: string,
    roleName: "owner" | "admin" | "analyst" | "viewer"
  ) => {
    if (!accessToken || !activeOrgId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<MemberOut>(`/api/v1/organizations/members/${targetUserId}`, {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ role_name: roleName }),
      });
      await loadData();
      setSuccessMsg("Member role updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update member role.");
    } finally {
      setSaving(false);
    }
  };

  const handleCreateConnection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrgId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<ConnectionOut>("/api/v1/connections", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          provider_key: connProvider,
          display_name: connName,
          auth_mode: connMode,
          credentials: connMode === "aws_iam_role" ? { role_arn: awsRoleArn } : null,
        }),
      });
      setConnName("");
      setAwsRoleArn("");
      await loadData();
      setSuccessMsg("Cloud connection added.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create connection.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteConnection = async (id: string) => {
    if (!accessToken || !activeOrgId) return;
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<void>(`/api/v1/connections/${id}`, {
        method: "DELETE",
        accessToken,
        organizationId: activeOrgId,
      });
      await loadData();
      setSuccessMsg("Cloud connection removed.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete connection.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Organization Settings</h1>
          <p className="mt-1 text-sm text-slate-400">
            Workspace governance, RBAC memberships, read-only connectors, and immutable audit logs.
          </p>
        </div>

        {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}
        {successMsg && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            {successMsg}
          </div>
        )}

        {loading ? (
          <LoadingState label="Loading settings..." />
        ) : (
          <div className="space-y-6">
            {/* Workspace Profile */}
            <section className="rounded-xl border border-white/[0.08] bg-[#111722] p-6">
              <h2 className="mb-4 text-sm font-semibold text-slate-100">Organization Profile</h2>
              <form onSubmit={handleRenameOrg} className="flex flex-wrap items-end gap-4">
                <div className="min-w-[240px] flex-1">
                  <label className="mb-1 block text-xs text-slate-400">Organization Name</label>
                  <input
                    type="text"
                    value={orgName}
                    disabled={!hasPermission("org:manage")}
                    onChange={(e) => setOrgName(e.target.value)}
                    className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 disabled:opacity-60"
                  />
                </div>
                <div className="font-tabular text-xs text-slate-400">
                  Slug: {org?.slug} · Currency: {org?.reporting_currency} · Retention:{" "}
                  {org?.retention_months}m
                </div>
                {hasPermission("org:manage") && (
                  <button
                    type="submit"
                    disabled={saving}
                    className="rounded-md bg-sky-500 px-4 py-2 text-xs font-medium text-slate-950 hover:bg-sky-400 disabled:opacity-60"
                  >
                    {saving ? "Saving..." : "Save Changes"}
                  </button>
                )}
              </form>
            </section>

            {/* Cloud Connections */}
            {hasPermission("connectors:read") && (
              <section className="rounded-xl border border-white/[0.08] bg-[#111722] p-6">
                <div className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <KeyRound className="h-4 w-4 text-sky-400" />
                  <span>Read-Only Cloud Connections</span>
                </div>

                {hasPermission("connectors:write") && (
                  <form
                    onSubmit={handleCreateConnection}
                    className="mb-5 grid grid-cols-1 gap-3 rounded-lg border border-white/[0.06] bg-[#0B0F14] p-4 sm:grid-cols-4"
                  >
                    <input
                      type="text"
                      required
                      placeholder="Connection Display Name"
                      value={connName}
                      onChange={(e) => setConnName(e.target.value)}
                      className="rounded border border-white/[0.1] bg-[#111722] px-3 py-1.5 text-xs text-slate-100"
                    />
                    <select
                      value={connProvider}
                      onChange={(e) =>
                        setConnProvider(e.target.value as "aws" | "azure" | "gcp" | "manual")
                      }
                      className="rounded border border-white/[0.1] bg-[#111722] px-3 py-1.5 text-xs text-slate-100"
                    >
                      <option value="manual">Manual Upload Profile</option>
                      <option value="aws">AWS</option>
                      <option value="azure">Microsoft Azure</option>
                      <option value="gcp">Google Cloud</option>
                    </select>
                    <select
                      value={connMode}
                      onChange={(e) =>
                        setConnMode(e.target.value as "upload_only" | "aws_iam_role")
                      }
                      className="rounded border border-white/[0.1] bg-[#111722] px-3 py-1.5 text-xs text-slate-100"
                    >
                      <option value="upload_only">Upload Only</option>
                      <option value="aws_iam_role">AWS IAM Role (Read-Only)</option>
                    </select>
                    <button
                      type="submit"
                      className="rounded bg-sky-500 px-3 py-1.5 text-xs font-medium text-slate-950 hover:bg-sky-400"
                    >
                      Add Connection
                    </button>
                    {connMode === "aws_iam_role" && (
                      <input
                        type="text"
                        required
                        placeholder="arn:aws:iam::123456789012:role/CloudPulseReadOnly"
                        value={awsRoleArn}
                        onChange={(e) => setAwsRoleArn(e.target.value)}
                        className="rounded border border-white/[0.1] bg-[#111722] px-3 py-1.5 text-xs text-slate-100 sm:col-span-4"
                      />
                    )}
                  </form>
                )}

                {connections.length === 0 ? (
                  <p className="text-xs text-slate-400">No connections configured yet.</p>
                ) : (
                  <div className="space-y-2">
                    {connections.map((c) => (
                      <div
                        key={c.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded border border-white/[0.06] bg-[#0B0F14] px-4 py-2.5 text-xs"
                      >
                        <div>
                          <span className="font-medium text-slate-100">{c.display_name}</span>
                          <span className="ml-2 uppercase text-sky-300">{c.provider_key}</span>
                          <span className="ml-2 text-slate-400">({c.auth_mode})</span>
                          {c.external_id && (
                            <span className="font-tabular ml-3 text-slate-400">
                              ExternalId: {c.external_id}
                            </span>
                          )}
                        </div>
                        {hasPermission("connectors:write") && (
                          <button
                            type="button"
                            onClick={() => void handleDeleteConnection(c.id)}
                            aria-label={`Delete ${c.display_name}`}
                            className="text-slate-400 hover:text-rose-400"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Members */}
            {hasPermission("members:read") && (
              <section className="rounded-xl border border-white/[0.08] bg-[#111722] p-6">
                <div className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <UserPlus className="h-4 w-4 text-sky-400" />
                  <span>Organization Members ({members.length})</span>
                </div>

                {hasPermission("members:manage") && (
                  <form onSubmit={handleInviteMember} className="mb-4 flex flex-wrap gap-3">
                    <input
                      type="email"
                      required
                      placeholder="Registered user email"
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      className="min-w-[220px] flex-1 rounded border border-white/[0.1] bg-[#0B0F14] px-3 py-1.5 text-xs text-slate-100"
                    />
                    <select
                      value={inviteRole}
                      onChange={(e) =>
                        setInviteRole(e.target.value as "admin" | "analyst" | "viewer")
                      }
                      className="rounded border border-white/[0.1] bg-[#0B0F14] px-3 py-1.5 text-xs text-slate-100"
                    >
                      <option value="analyst">Analyst</option>
                      <option value="viewer">Viewer</option>
                      <option value="admin">Admin</option>
                    </select>
                    <button
                      type="submit"
                      className="rounded bg-sky-500 px-3 py-1.5 text-xs font-medium text-slate-950 hover:bg-sky-400"
                    >
                      Add Member
                    </button>
                  </form>
                )}

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.08] text-slate-400">
                      <tr>
                        <th className="py-2 pr-4">Name</th>
                        <th className="py-2 pr-4">Email</th>
                        <th className="py-2 pr-4">Role</th>
                        <th className="py-2">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {members.map((m) => (
                        <tr key={m.user_id}>
                          <td className="py-2.5 pr-4 text-slate-100">{m.full_name}</td>
                          <td className="py-2.5 pr-4 text-slate-300">{m.email}</td>
                          <td className="py-2.5 pr-4">
                            {hasPermission("members:manage") && !isDemo && m.user_id !== user?.id ? (
                              <select
                                aria-label={`Role for ${m.email}`}
                                value={m.role_name}
                                disabled={saving}
                                onChange={(e) =>
                                  void handleRoleChange(
                                    m.user_id,
                                    e.target.value as "owner" | "admin" | "analyst" | "viewer"
                                  )
                                }
                                className="rounded border border-white/[0.1] bg-[#0B0F14] px-2 py-1 text-xs uppercase text-sky-300 disabled:opacity-60"
                              >
                                <option value="owner">OWNER</option>
                                <option value="admin">ADMIN</option>
                                <option value="analyst">ANALYST</option>
                                <option value="viewer">VIEWER</option>
                              </select>
                            ) : (
                              <span className="uppercase text-sky-300">{m.role_name}</span>
                            )}
                          </td>
                          <td className="py-2.5 text-emerald-300">{m.status}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}

            {/* Audit Logs */}
            {hasPermission("audit:read") && auditLogs && (
              <section className="rounded-xl border border-white/[0.08] bg-[#111722] p-6">
                <div className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <Shield className="h-4 w-4 text-sky-400" />
                  <span>Immutable Audit Logs (Latest {auditLogs.items.length})</span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.08] text-slate-400">
                      <tr>
                        <th className="py-2 pr-4">Timestamp</th>
                        <th className="py-2 pr-4">Action</th>
                        <th className="py-2 pr-4">Resource</th>
                        <th className="py-2">Details</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {auditLogs.items.map((log) => (
                        <tr key={log.id}>
                          <td className="font-tabular py-2 pr-4 text-slate-400">
                            {new Date(log.created_at).toISOString()}
                          </td>
                          <td className="font-tabular py-2 pr-4 text-sky-300">{log.action}</td>
                          <td className="py-2 pr-4 text-slate-300">{log.resource_type}</td>
                          <td className="font-tabular py-2 text-slate-400">
                            {JSON.stringify(log.details)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
