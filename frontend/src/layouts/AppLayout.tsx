import {
  BarChart3,
  Bell,
  Briefcase,
  CalendarClock,
  ClipboardList,
  Compass,
  FileText,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Newspaper,
  Settings,
  UserCircle2,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useApiHealth } from "../hooks/useApiHealth";
import { Badge } from "../components/ui/Badge";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/opportunities", label: "Opportunities", icon: Briefcase },
  { to: "/government-jobs", label: "Government Jobs", icon: Landmark },
  { to: "/exams", label: "Exams", icon: CalendarClock },
  { to: "/applications", label: "Application Tracker", icon: ClipboardList },
  { to: "/alerts", label: "Alerts", icon: Bell },
  { to: "/digest", label: "Daily Digest", icon: Newspaper },
  { to: "/resumes", label: "Resumes", icon: FileText },
  { to: "/assistant", label: "AI Assistant", icon: MessageSquareText },
  { to: "/insights", label: "Career Insights", icon: BarChart3 },
  { to: "/profile", label: "Candidate Profile", icon: UserCircle2 },
  { to: "/settings", label: "Settings", icon: Settings },
];

const PAGE_META: Record<string, { title: string; subtitle: string }> = {
  "/": {
    title: "Dashboard",
    subtitle: "Unified career intelligence and opportunity monitoring overview",
  },
  "/opportunities": {
    title: "Opportunities",
    subtitle: "Normalized private-sector jobs, internships, and public listings",
  },
  "/government-jobs": {
    title: "Government Jobs",
    subtitle: "Banking, SSC, PSU, Railways, TNPSC, UPSC, and Central Govt notifications",
  },
  "/exams": {
    title: "Exams",
    subtitle: "Competitive examination calendars, deadlines, and admit-card tracking",
  },
  "/applications": {
    title: "Application Tracker",
    subtitle: "Manually tracked job applications and exam registrations",
  },
  "/alerts": {
    title: "Alerts",
    subtitle: "Deduplicated deadline, exam, corrigendum, and eligibility alerts",
  },
  "/digest": {
    title: "Daily Digest",
    subtitle: "Morning summary of opportunities, deadlines, exams, and updates (IST)",
  },
  "/resumes": {
    title: "Resumes & Skill Intelligence",
    subtitle: "Private PDF versioning, evidence-backed parsing, skill review, and comparisons",
  },
  "/assistant": {
    title: "AI Career Assistant",
    subtitle: "Evidence-grounded LangGraph assistant with citations and approval-gated actions",
  },
  "/insights": {
    title: "Career Insights",
    subtitle: "Deterministic match scoring, skill demand, application funnel, and recommendations",
  },
  "/profile": {
    title: "Candidate Profile",
    subtitle: "Editable eligibility details, skills, compensation, and alert preferences",
  },
  "/settings": {
    title: "Settings",
    subtitle: "Source registry, API health, and monitoring configuration",
  },
};

export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();
  const { health, loading, error } = useApiHealth();

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };
  const meta = PAGE_META[location.pathname] ?? {
    title: "CAREEROS",
    subtitle: "Unified Career Intelligence Platform",
  };

  const istTime = new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(new Date());

  const sidebarContent = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center gap-2.5 border-b border-border px-5">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-white">
          <Compass className="h-4 w-4" strokeWidth={2} />
        </div>
        <div className="min-w-0">
          <div className="text-sm font-semibold tracking-tight text-slate-900">CAREEROS</div>
          <div className="text-[11px] font-medium text-slate-500">Career Intelligence</div>
        </div>
        <button
          type="button"
          onClick={() => setMobileOpen(false)}
          className="ml-auto rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium transition-colors ${
                  isActive
                    ? "bg-brand-soft text-brand-text"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <Icon
                    className={`h-4 w-4 shrink-0 ${
                      isActive ? "text-brand" : "text-slate-400"
                    }`}
                    strokeWidth={1.85}
                  />
                  <span className="truncate">{item.label}</span>
                </>
              )}
            </NavLink>
          );
        })}
      </nav>

      <div className="border-t border-border p-4">
        <div className="rounded-lg bg-surface-subtle p-3 ring-1 ring-inset ring-border">
          <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
            <span>Scope</span>
            <span className="text-slate-700">India · TN</span>
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[11px] font-medium text-slate-500">
            <span>Pay Floor</span>
            <span className="text-slate-700">₹6 LPA+</span>
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[11px] font-medium text-slate-500">
            <span>Timezone</span>
            <span className="text-slate-700">IST (UTC stored)</span>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-surface-subtle text-slate-900">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 border-r border-border bg-surface lg:fixed lg:inset-y-0 lg:flex lg:flex-col">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/30 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-64 flex-col bg-surface shadow-xl">
            {sidebarContent}
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-border bg-surface/95 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="truncate text-base font-semibold tracking-tight text-slate-900">
                {meta.title}
              </h1>
              <p className="hidden truncate text-xs text-slate-500 sm:block">
                {meta.subtitle}
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <span className="hidden text-xs font-medium text-slate-500 md:inline">
              IST · {istTime}
            </span>
            {loading ? (
              <Badge tone="slate">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-slate-400" />
                Checking API
              </Badge>
            ) : error || health?.status !== "ok" ? (
              <Badge tone="red">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-500" />
                API Offline
              </Badge>
            ) : (
              <Badge tone="green">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
                API Connected
              </Badge>
            )}
            {user && (
              <div className="flex items-center gap-2 border-l border-border pl-2.5">
                <span className="hidden max-w-[160px] truncate text-xs font-medium text-slate-700 sm:inline">
                  {user.email}
                </span>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  className="inline-flex items-center gap-1 rounded-lg border border-border bg-surface px-2.5 py-1 text-xs font-medium text-slate-600 transition-colors hover:bg-surface-muted hover:text-slate-900"
                  aria-label="Sign out"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Sign Out</span>
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

