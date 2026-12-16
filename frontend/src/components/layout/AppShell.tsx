import React from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopNavbar } from './TopNavbar';
import { PageGuide } from '../guide/PageGuide';

export const AppShell: React.FC = () => {
  return (
    // The shell is exactly one viewport tall: only <main> scrolls, so the
    // sidebar (and its Sign Out button) stays fixed however long a page is.
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-900">
      <a href="#app-main" className="skip-link">
        Skip to content
      </a>
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0 h-screen">
        <TopNavbar />
        <main
          id="app-main"
          tabIndex={-1}
          className="flex-1 p-6 overflow-y-auto"
          data-testid="app-main"
        >
          <PageGuide />
          <Outlet />
        </main>
      </div>
    </div>
  );
};
