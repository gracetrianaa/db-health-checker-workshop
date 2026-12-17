import { useState } from "react";
import { Outlet } from "react-router-dom";

import { MobileSidebar, SidebarContent } from "@/app/Sidebar";
import { Topbar } from "@/app/Topbar";
import { DemoBanner } from "@/components/DemoBanner";

export function AppShell() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  return (
    <div className="min-h-screen bg-background text-foreground">
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-64 lg:block">
        <SidebarContent />
      </aside>

      <div className="flex min-h-screen flex-col lg:pl-64">
        <Topbar onOpenMobileNav={() => setMobileNavOpen(true)} />
        <DemoBanner />
        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1440px]">
            <Outlet />
          </div>
        </main>
        <footer className="px-4 pb-5 text-center text-[11px] text-muted-foreground sm:px-6 lg:px-8">
          DB Sentinel &middot; PostgreSQL Database Inventory &amp; Operations Monitoring
        </footer>
      </div>

      <MobileSidebar open={mobileNavOpen} onOpenChange={setMobileNavOpen} />
    </div>
  );
}
