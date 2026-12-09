'use client';

import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Eye, EyeOff, Loader2, Moon, Sun } from 'lucide-react';
import { BrandLogo } from '@/components/BrandLogo';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { UserProfile } from '@/types/agrinexus';

export default function LoginPage() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const { theme, toggleTheme } = useAuthStore();

  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  function switchMode(next: 'login' | 'register') {
    setMode(next);
    setError('');
    setPassword('');
    setShowPassword(false);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Enter a valid email address.');
      return;
    }
    if (mode === 'register') {
      if (!fullName.trim()) {
        setError('Enter your name.');
        return;
      }
      if (password.length < 6) {
        setError('Password must be at least 6 characters.');
        return;
      }
    } else if (!password) {
      setError('Enter your password.');
      return;
    }

    setLoading(true);
    try {
      const endpoint = mode === 'login' ? '/api/auth/login' : '/api/auth/register';
      const body =
        mode === 'login'
          ? { email: trimmedEmail, password }
          : { email: trimmedEmail, password, full_name: fullName.trim() };
      const res = await apiFetch<{ access_token: string; user: UserProfile }>(endpoint, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setSession(res.access_token, res.user);
      router.push('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleDemoAccess() {
    setError('');
    setDemoLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; user: UserProfile }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({
          email: 'demo@agrinexus.local',
          password: 'AgriNexus2026!',
        }),
      });
      setSession(res.access_token, res.user);
      router.push('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Demo sign-in unavailable');
    } finally {
      setDemoLoading(false);
    }
  }

  const isBusy = loading || demoLoading;

  return (
    <div className="relative min-h-screen flex flex-col justify-center bg-[var(--bg)] px-4 py-10">
      <div className="absolute right-4 top-4 sm:right-6 sm:top-6">
        <button
          type="button"
          onClick={toggleTheme}
          aria-label="Toggle theme"
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[var(--border)] bg-[var(--surface)] text-[var(--text-muted)] hover:bg-[var(--surface-muted)] transition-colors"
        >
          {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>

      <div className="mx-auto w-full max-w-[400px] space-y-6">
        <div className="flex justify-center">
          <BrandLogo variant="lockup" size="md" />
        </div>

        <div className="panel p-6 sm:p-7 space-y-5">
          <div className="space-y-1">
            <h1 className="text-lg font-semibold tracking-tight text-[var(--text)]">
              {mode === 'login' ? 'Welcome back' : 'Create your account'}
            </h1>
            {mode === 'login' && (
              <p className="text-sm text-[var(--text-muted)]">Sign in to your account.</p>
            )}
          </div>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {mode === 'register' && (
              <div className="space-y-1.5">
                <label
                  htmlFor="auth-name"
                  className="block text-xs font-medium text-[var(--text)]"
                >
                  Name
                </label>
                <input
                  id="auth-name"
                  name="name"
                  type="text"
                  autoComplete="name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                  disabled={isBusy}
                  className="h-10 w-full rounded-md border border-[var(--border)] bg-[var(--bg)] px-3 text-sm text-[var(--text)] placeholder:text-[var(--text-muted)]/60 focus:border-agri-600 focus:outline-none disabled:opacity-60"
                  required
                />
              </div>
            )}

            <div className="space-y-1.5">
              <label
                htmlFor="auth-email"
                className="block text-xs font-medium text-[var(--text)]"
              >
                Email address
              </label>
              <input
                id="auth-email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                disabled={isBusy}
                className="h-10 w-full rounded-md border border-[var(--border)] bg-[var(--bg)] px-3 text-sm text-[var(--text)] placeholder:text-[var(--text-muted)]/60 focus:border-agri-600 focus:outline-none disabled:opacity-60"
                required
              />
            </div>

            <div className="space-y-1.5">
              <label
                htmlFor="auth-password"
                className="block text-xs font-medium text-[var(--text)]"
              >
                Password
              </label>
              <div className="relative">
                <input
                  id="auth-password"
                  name="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === 'register' ? 'At least 6 characters' : 'Enter your password'}
                  disabled={isBusy}
                  className="h-10 w-full rounded-md border border-[var(--border)] bg-[var(--bg)] pl-3 pr-10 text-sm text-[var(--text)] placeholder:text-[var(--text-muted)]/60 focus:border-agri-600 focus:outline-none disabled:opacity-60"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  className="absolute right-1 top-1/2 -translate-y-1/2 inline-flex h-8 w-8 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && <AlertBanner variant="error">{error}</AlertBanner>}

            <button
              type="submit"
              disabled={isBusy}
              className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-md bg-agri-600 px-4 text-sm font-medium text-white hover:bg-agri-700 disabled:opacity-50 transition-colors"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              {loading
                ? mode === 'login'
                  ? 'Signing in...'
                  : 'Creating account...'
                : mode === 'login'
                  ? 'Sign in'
                  : 'Create account'}
            </button>
          </form>

          <div className="text-center text-xs text-[var(--text-muted)]">
            {mode === 'login' ? (
              <>
                Don&apos;t have an account?{' '}
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => switchMode('register')}
                  className="font-medium text-agri-600 hover:underline dark:text-agri-200 disabled:opacity-50"
                >
                  Create account
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => switchMode('login')}
                  className="font-medium text-agri-600 hover:underline dark:text-agri-200 disabled:opacity-50"
                >
                  Sign in
                </button>
              </>
            )}
          </div>

          {mode === 'login' && (
            <div className="border-t border-[var(--border)] pt-4">
              <button
                type="button"
                disabled={isBusy}
                onClick={handleDemoAccess}
                className="inline-flex h-9 w-full items-center justify-center gap-2 rounded-md border border-[var(--border)] bg-[var(--surface-muted)]/60 px-3 text-xs font-medium text-[var(--text)] hover:bg-[var(--surface-muted)] disabled:opacity-50 transition-colors"
              >
                {demoLoading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                {demoLoading ? 'Opening demo workspace...' : 'Sign in with demo account'}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
