import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Lunar Ice Detection | Chandrayaan-2 DFSAR Analysis',
  description: 'Detection and Characterization of Subsurface Ice in Lunar South Polar Regions Using Chandrayaan-2 Radar and Imagery Data',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="antialiased">
        {children}
      </body>
    </html>
  );
}
