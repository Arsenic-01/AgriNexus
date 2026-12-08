'use client';

import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import type { UserProfile } from '@/types/agrinexus';

interface AuthState {
  token: string | null;
  user: UserProfile | null;
  activeJobId: string | null;
  theme: 'light' | 'dark';
  hasHydrated: boolean;
  setHasHydrated: (v: boolean) => void;
  setSession: (token: string, user: UserProfile) => void;
  setActiveJobId: (jobId: string | null) => void;
  toggleTheme: () => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      activeJobId: null,
      theme: 'light',
      hasHydrated: false,
      setHasHydrated: (hasHydrated) => set({ hasHydrated }),
      setSession: (token, user) => set({ token, user }),
      setActiveJobId: (activeJobId) => set({ activeJobId }),
      toggleTheme: () =>
        set((s) => ({ theme: s.theme === 'light' ? 'dark' : 'light' })),
      logout: () => set({ token: null, user: null, activeJobId: null }),
    }),
    {
      name: 'apollo-agrinexus-session',
      partialize: (state) => ({
        token: state.token,
        user: state.user,
        activeJobId: state.activeJobId,
        theme: state.theme,
      }),
      onRehydrateStorage: () => (state) => {
        state?.setHasHydrated(true);
      },
    }
  )
);
