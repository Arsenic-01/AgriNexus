'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  BookOpenCheck,
  Box,
  Cpu,
  Droplets,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  Moon,
  PlayCircle,
  Settings,
  Sun,
  Thermometer,
  User as UserIcon,
  X,
} from 'lucide-react';
import { BrandLogo } from '@/components/BrandLogo';
import { useAuthStore } from '@/stores/authStore';

const NAV_ITEMS = [
  { href: '/', label: 'Overview', icon: LayoutDashboard },
  { href: '/farms', label: 'Farms & 2D Editor', icon: Map },
  { href: '/jobs', label: 'Simulation Jobs', icon: PlayCircle },
  { href: '/digital-twin', label: '3D Digital Twin', icon: Box },
  { href: '/sensors', label: 'Sensors & Faults', icon: Thermometer },
  { href: '/irrigation', label: 'Irrigation & Rights', icon: Droplets },
  { href: '/ledger', label: 'Water Ledger', icon: BookOpenCheck },
  { href: '/predictions', label: 'ML Models', icon: Cpu },
  { href: '/analytics', label: 'Benchmarks', icon: BarChart3 },
  { href: '/settings', label: 'Settings', icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { token, user, activeJobId, theme, hasHydrated, toggleTheme, logout } = useAuthStore();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    if (hasHydrated && !token && pathname !== '/login') {
      router.replace('/login');
    }
  }, [hasHydrated, token, pathname, router]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMobileNavOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  if (pathname === '/login') {
    return <>{children}</>;
  }

  if (!hasHydrated || !token) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-[var(--bg)] text-sm text-[var(--text-muted)]">
        <BrandLogo variant="app-icon" size="lg" />
        <span>Loading workspace...</span>
      </div>
    );
  }

  const activeNav = NAV_ITEMS.find((item) =>
    item.href === '/' ? pathname === '/' : pathname.startsWith(item.href)
  );
  const pageSectionTitle =
    pathname === '/jobs/new' ? 'New Simulation Job' : activeNav?.label || 'Apollo AgriNexus';

  return (
    <div className="flex min-h-screen">
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setMobileNavOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Primary Navigation"
        className={`fixed inset-y-0 left-0 z-40 w-60 shrink-0 border-r border-[var(--border)] bg-[var(--surface)] flex flex-col transition-transform duration-150 md:sticky md:top-0 md:bottom-auto md:h-screen md:translate-x-0 ${
          mobileNavOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="border-b border-[var(--border)] px-4 py-3.5 flex items-center justify-between gap-2">
          <Link
            href="/"
            onClick={() => setMobileNavOpen(false)}
            className="min-w-0 rounded focus-visible:outline-offset-4"
          >
            <BrandLogo variant="lockup" size="md" />
          </Link>
          <button
            type="button"
            onClick={() => setMobileNavOpen(false)}
            aria-label="Close navigation menu"
            className="rounded p-1 text-[var(--text-muted)] hover:bg-[var(--surface-muted)] md:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <nav className="flex-1 space-y-0.5 px-2.5 py-3 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.href === '/' ? pathname === '/' : pathname.startsWith(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileNavOpen(false)}
                className={`flex items-center gap-2.5 rounded px-3 py-2 text-xs font-medium transition-colors ${
                  active
                    ? 'bg-agri-600 text-white'
                    : 'text-[var(--text-muted)] hover:bg-[var(--surface-muted)] hover:text-[var(--text)]'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>

        <div className="border-t border-[var(--border)] p-3 text-xs space-y-2.5">
          {activeJobId && (
            <Link
              href={`/jobs/${activeJobId}`}
              onClick={() => setMobileNavOpen(false)}
              className="flex items-center gap-2 rounded-md border border-[var(--border)] bg-[var(--surface-muted)] px-2.5 py-1.5 text-[11px] hover:border-agri-600 transition-colors"
            >
              <Activity className="h-3.5 w-3.5 text-agri-600 shrink-0" />
              <span className="truncate font-medium">Active Job: {activeJobId.slice(0, 8)}</span>
            </Link>
          )}
          <div className="flex items-center gap-2.5 rounded-md border border-[var(--border)] bg-[var(--bg)]/60 p-2">
            <Link
              href="/settings"
              onClick={() => setMobileNavOpen(false)}
              title="Account settings & profile"
              className="flex min-w-0 flex-1 items-center gap-2.5 group"
            >
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-agri-600/15 text-agri-700 dark:text-agri-300 ring-1 ring-agri-600/30 font-semibold">
                {user?.full_name ? (
                  user.full_name
                    .split(' ')
                    .filter(Boolean)
                    .slice(0, 2)
                    .map((p) => p[0]?.toUpperCase())
                    .join('')
                ) : (
                  <UserIcon className="h-4 w-4" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <div className="font-medium truncate group-hover:text-agri-600 transition-colors">
                  {user?.full_name || user?.email || 'Account'}
                </div>
                <div className="flex items-center gap-1.5 text-[10px] text-[var(--text-muted)]">
                  <span className="capitalize rounded bg-[var(--surface-muted)] px-1.5 py-0.5 font-medium">
                    {user?.role || 'user'}
                  </span>
                  <span className="truncate">{user?.email}</span>
                </div>
              </div>
            </Link>
            <button
              type="button"
              onClick={() => {
                setMobileNavOpen(false);
                logout();
                router.push('/login');
              }}
              aria-label="Sign out"
              title="Sign out"
              className="shrink-0 rounded p-1.5 text-[var(--text-muted)] hover:bg-red-500/10 hover:text-red-500 transition-colors"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-12 border-b border-[var(--border)] bg-[var(--surface)] px-4 sm:px-5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
              className="rounded border border-[var(--border)] p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-muted)] md:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <span className="md:hidden shrink-0">
              <BrandLogo variant="symbol" size="sm" />
            </span>
            <span className="text-xs font-medium text-[var(--text)] truncate md:hidden">
              {pageSectionTitle}
            </span>
            <div className="hidden md:flex items-center gap-2 min-w-0">
              <span className="text-xs font-medium text-[var(--text)] truncate">
                {pageSectionTitle}
              </span>
              <span className="rounded bg-[var(--surface-muted)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-muted)]">
                Simulation
              </span>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle theme"
              title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
              className="rounded border border-[var(--border)] p-1.5 text-[var(--text-muted)] hover:bg-[var(--surface-muted)]"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>
        <main className="flex-1 p-4 sm:p-5 overflow-x-hidden">{children}</main>
      </div>
    </div>
  );
}
