import { Link, NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "./store/auth";
import { LoginPage, RegisterPage } from "./pages/AuthPages";
import Dashboard from "./pages/Dashboard";
import { InvoiceDetail, InvoiceList } from "./pages/Invoices";
import { BudgetsPage, PurchaseOrdersPage, SettingsPage, SuppliersPage } from "./pages/Crud";
import { AnalyticsPage, AssistantPage, AuditPage, BooksPage, PaymentsPage } from "./pages/OtherPages";
import LanguageSelector from "./components/LanguageSelector";

function Layout({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const links = [
    ["/", "📊", t("dashboard")], ["/invoices", "🧾", t("invoices")], ["/suppliers", "🏪", t("suppliers")],
    ["/purchase-orders", "📦", t("purchase_orders")], ["/payments", "💳", t("payment_center")],
    ["/budgets", "🎯", t("budgets")], ["/books", "📚", t("books")], ["/assistant", "🤖", "ONE"],
    ["/analytics", "📈", t("analytics")], ["/audit", "🔗", t("audit_logs")], ["/settings", "⚙️", t("settings")],
  ] as const;
  const linkCls = ({ isActive }: { isActive: boolean }) =>
    `flex items-center gap-2 rounded-lg px-3 py-2 text-sm ${isActive ? "bg-emerald-600 text-white shadow" : "text-slate-200 hover:bg-white/10"}`;
  return (
    <div className="min-h-screen lg:flex">
      {/* Sidebar (desktop) */}
      <aside className="hidden w-64 shrink-0 flex-col bg-gradient-to-b from-slate-900 via-emerald-950 to-teal-950 p-4 text-white lg:flex lg:min-h-screen lg:sticky lg:top-0">
        <Link to="/" className="px-2 py-1">
          <div className="text-2xl font-extrabold tracking-tight">🧮 {t("app_name")}</div>
          <div className="text-xs text-emerald-200">{t("tagline")}</div>
        </Link>
        <div className="mt-3 rounded-xl bg-white/10 px-3 py-2 text-xs font-semibold text-amber-200" role="note">⚠ {t("sandbox_banner")}</div>
        <nav className="mt-4 flex-1 space-y-1 overflow-y-auto" aria-label="main">
          {links.map(([to, icon, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={linkCls}><span aria-hidden>{icon}</span>{label}</NavLink>
          ))}
        </nav>
        <div className="mt-4 rounded-xl bg-white/10 p-3">
          <div className="font-medium">{user?.full_name}</div>
          <div className="text-xs text-slate-300">{user?.email} · {user?.role}</div>
          <div className="mt-2 flex items-center justify-between gap-2">
            <LanguageSelector />
            <button onClick={logout} className="rounded-lg bg-white/15 px-3 py-1 text-sm hover:bg-white/25">{t("logout")}</button>
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        {/* Mobile top bar */}
        <header className="sticky top-0 z-20 bg-gradient-to-r from-emerald-950 to-teal-900 text-white shadow lg:hidden">
          <div className="flex items-center gap-2 px-4 py-2">
            <Link to="/" className="text-lg font-extrabold">🧮 {t("app_name")}</Link>
            <span className="rounded bg-amber-400/90 px-2 py-0.5 text-[11px] font-bold text-slate-900">{t("sandbox_short")}</span>
            <div className="ml-auto flex items-center gap-2">
              <LanguageSelector />
              <button onClick={logout} className="rounded-lg bg-white/15 px-3 py-1 text-sm">{t("logout")}</button>
            </div>
          </div>
          <nav className="flex gap-1 overflow-x-auto px-3 pb-2" aria-label="main mobile">
            {links.map(([to, icon, label]) => (
              <NavLink key={to} to={to} end={to === "/"}
                className={({ isActive }) => `whitespace-nowrap rounded-lg px-3 py-1.5 text-sm ${isActive ? "bg-emerald-500 text-white" : "bg-white/10"}`}>
                {icon} {label}
              </NavLink>
            ))}
          </nav>
        </header>
        <div className="animate-fadein">{children}</div>
        <footer className="px-4 py-6 text-center text-xs text-slate-400">MUNIM AI · Sandbox demo · {t("sandbox_banner")} · Synthetic data only</footer>
      </div>
    </div>
  );
}

function Protected({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  const { t } = useTranslation();
  if (loading) return <p className="p-8 text-xl">{t("loading")}</p>;
  if (!user) return <Navigate to="/login" replace />;
  return <Layout>{children}</Layout>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/" element={<Protected><Dashboard /></Protected>} />
      <Route path="/invoices" element={<Protected><InvoiceList /></Protected>} />
      <Route path="/invoices/:id" element={<Protected><InvoiceDetail /></Protected>} />
      <Route path="/suppliers" element={<Protected><SuppliersPage /></Protected>} />
      <Route path="/purchase-orders" element={<Protected><PurchaseOrdersPage /></Protected>} />
      <Route path="/payments" element={<Protected><PaymentsPage /></Protected>} />
      <Route path="/budgets" element={<Protected><BudgetsPage /></Protected>} />
      <Route path="/books" element={<Protected><BooksPage /></Protected>} />
      <Route path="/assistant" element={<Protected><AssistantPage /></Protected>} />
      <Route path="/analytics" element={<Protected><AnalyticsPage /></Protected>} />
      <Route path="/audit" element={<Protected><AuditPage /></Protected>} />
      <Route path="/settings" element={<Protected><SettingsPage /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
