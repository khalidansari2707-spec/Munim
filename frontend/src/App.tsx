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
    ["/", t("dashboard")], ["/invoices", t("invoices")], ["/suppliers", t("suppliers")],
    ["/purchase-orders", t("purchase_orders")], ["/payments", t("payment_center")],
    ["/budgets", t("budgets")], ["/books", t("books")], ["/assistant", "ONE"],
    ["/analytics", t("analytics")], ["/audit", t("audit_logs")], ["/settings", t("settings")],
  ] as const;
  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-10 bg-white shadow-sm">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-2">
          <Link to="/" className="text-lg font-bold">{t("app_name")}</Link>
          <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold" role="note">{t("sandbox_banner")}</span>
          <span className="hidden text-sm text-slate-500 md:inline">{user?.full_name} ({user?.role})</span>
          <div className="ml-auto flex items-center gap-2">
            <LanguageSelector />
            <button onClick={logout} className="rounded border px-3 py-1">{t("logout")}</button>
          </div>
        </div>
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-4 pb-2" aria-label="main">
          {links.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"}
              className={({ isActive }) => `whitespace-nowrap rounded px-3 py-1.5 text-sm ${isActive ? "bg-emerald-700 text-white" : "bg-slate-100"}`}>
              {label}
            </NavLink>
          ))}
        </nav>
      </header>
      {children}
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
