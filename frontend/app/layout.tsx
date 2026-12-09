import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import './globals.css';
import { Providers } from '@/components/Providers';
import { AppShell } from '@/components/AppShell';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: {
    default: 'Apollo AgriNexus',
    template: '%s — Apollo AgriNexus',
  },
  description:
    'Multi-field irrigation digital twin, sensor reliability telemetry, and water ledger management.',
  icons: {
    icon: '/icon.svg',
    shortcut: '/icon.svg',
    apple: '/brand/apollo-agrinexus-app-icon.svg',
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className={inter.className}>
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}
