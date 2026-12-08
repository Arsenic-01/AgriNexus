'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { KeyRound, Save, Trash2, User as UserIcon } from 'lucide-react';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { UserProfile } from '@/types/agrinexus';

export default function SettingsPage() {
  const router = useRouter();
  const { user, theme, toggleTheme, setSession, logout } = useAuthStore();

  const [fullName, setFullName] = useState(user?.full_name || '');
  const [email, setEmail] = useState(user?.email || '');
  const [profileBusy, setProfileBusy] = useState(false);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);

  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setMessage('');
    setProfileBusy(true);
    try {
      const res = await apiFetch<{ user: UserProfile; access_token: string }>('/api/auth/me', {
        method: 'PATCH',
        body: JSON.stringify({ full_name: fullName, email }),
      });
      setSession(res.access_token, res.user);
      setMessage('Account profile updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update profile');
    } finally {
      setProfileBusy(false);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setMessage('');
    if (newPassword.length < 6) {
      setError('New password must be at least 6 characters.');
      return;
    }
    setPasswordBusy(true);
    try {
      const res = await apiFetch<{ user: UserProfile; access_token: string }>('/api/auth/me', {
        method: 'PATCH',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setSession(res.access_token, res.user);
      setCurrentPassword('');
      setNewPassword('');
      setMessage('Password updated successfully.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update password');
    } finally {
      setPasswordBusy(false);
    }
  }

  async function handleDeleteAccount() {
    setError('');
    setMessage('');
    setDeleteBusy(true);
    try {
      await apiFetch('/api/auth/me', { method: 'DELETE' });
      logout();
      router.push('/login');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete account');
      setDeleteBusy(false);
    }
  }

  const initials = (user?.full_name || user?.email || 'U')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join('');

  return (
    <div className="max-w-2xl space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Platform &amp; Account Settings</h1>
        <p className="text-xs text-[var(--text-muted)]">
          Manage your profile, credentials, display theme, and account lifecycle
        </p>
      </div>

      {error && (
        <div className="rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}
      {message && (
        <div className="rounded border border-agri-500 bg-agri-50 dark:bg-agri-900/30 px-3 py-2 text-xs text-agri-700 dark:text-agri-200">
          {message}
        </div>
      )}

      {/* Profile Header + Update Form */}
      <form onSubmit={handleSaveProfile} className="panel p-4 space-y-4 text-xs">
        <div className="flex items-center gap-3 border-b border-[var(--border)] pb-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-full bg-agri-600/15 text-agri-700 dark:text-agri-300 ring-1 ring-agri-600/35 font-semibold text-sm">
            {initials || <UserIcon className="h-5 w-5" />}
          </div>
          <div>
            <div className="text-sm font-semibold">{user?.full_name || user?.email}</div>
            <div className="text-[11px] text-[var(--text-muted)]">
              Role: <strong className="capitalize">{user?.role}</strong>
              {user?.created_at ? ` · Joined ${user.created_at.slice(0, 10)}` : ''}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block font-medium mb-1">Full Name</label>
            <input
              type="text"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5"
              required
            />
          </div>
          <div>
            <label className="block font-medium mb-1">Email Address</label>
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5"
              required
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={profileBusy}
            className="flex items-center gap-1.5 rounded bg-agri-600 px-3 py-1.5 font-medium text-white hover:bg-agri-700 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" /> {profileBusy ? 'Saving...' : 'Save Profile'}
          </button>
        </div>
      </form>

      {/* Password Update */}
      <form onSubmit={handleChangePassword} className="panel p-4 space-y-3 text-xs">
        <div className="flex items-center gap-1.5 text-sm font-semibold">
          <KeyRound className="h-4 w-4 text-agri-600" /> Change Password
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block font-medium mb-1">Current Password</label>
            <input
              type="password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5"
              required
            />
          </div>
          <div>
            <label className="block font-medium mb-1">New Password</label>
            <input
              type="password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Minimum 6 characters"
              className="w-full rounded border border-[var(--border)] bg-[var(--bg)] px-3 py-1.5"
              required
            />
          </div>
        </div>
        <div className="flex justify-end">
          <button
            type="submit"
            disabled={passwordBusy}
            className="rounded border border-[var(--border)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)] disabled:opacity-50"
          >
            {passwordBusy ? 'Updating...' : 'Update Password'}
          </button>
        </div>
      </form>

      {/* Appearance */}
      <div className="panel p-4 flex items-center justify-between text-xs">
        <div>
          <div className="text-sm font-semibold">Appearance Theme</div>
          <div className="text-[var(--text-muted)]">Switch between light agricultural operations and dark control room mode</div>
        </div>
        <button
          type="button"
          onClick={toggleTheme}
          className="rounded border border-[var(--border)] px-3 py-1.5 font-medium hover:bg-[var(--surface-muted)]"
        >
          Current: {theme === 'dark' ? 'Dark' : 'Light'} (Toggle)
        </button>
      </div>

      {/* Persistence Info */}
      <div className="panel p-4 space-y-1.5 text-xs">
        <h2 className="text-sm font-semibold">Persistence &amp; Simulation Scope</h2>
        <p className="text-[var(--text-muted)]">
          Running against FastAPI backend in local durable SQLite mode by default when Supabase environment credentials are omitted. Full Supabase PostgreSQL migrations and RLS policies are provided in <code>supabase/migrations/</code>.
        </p>
      </div>

      {/* Danger Zone: Delete Account */}
      <div className="panel border-red-400/50 p-4 space-y-2.5 text-xs">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-red-600 dark:text-red-400">Delete Account</div>
            <div className="text-[var(--text-muted)]">
              Permanently remove your user profile and all associated farms, simulations, and water ledger records.
            </div>
          </div>
          {!confirmDelete ? (
            <button
              type="button"
              onClick={() => setConfirmDelete(true)}
              className="flex shrink-0 items-center gap-1 rounded border border-red-400 px-3 py-1.5 font-medium text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30"
            >
              <Trash2 className="h-3.5 w-3.5" /> Delete Account
            </button>
          ) : (
            <div className="flex shrink-0 items-center gap-2">
              <button
                type="button"
                disabled={deleteBusy}
                onClick={handleDeleteAccount}
                className="rounded bg-red-600 px-3 py-1.5 font-medium text-white hover:bg-red-700 disabled:opacity-50"
              >
                {deleteBusy ? 'Deleting...' : 'Confirm Delete'}
              </button>
              <button
                type="button"
                onClick={() => setConfirmDelete(false)}
                className="rounded border border-[var(--border)] px-2.5 py-1.5 hover:bg-[var(--surface-muted)]"
              >
                Cancel
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
