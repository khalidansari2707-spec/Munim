import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api } from "../api/client";
import { useAuth } from "../store/auth";
import LanguageSelector from "../components/LanguageSelector";

export default function Dashboard() {
  const { t } = useTranslation();
  const { user, logout } = useAuth();
  const biz = useQuery({ queryKey: ["business"], queryFn: api.getBusiness });
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="flex flex-wrap items-center justify-between gap-2 bg-white px-4 py-3 shadow-sm">
        <strong className="text-xl">{t("app_name")}</strong>
        <span className="rounded bg-amber-100 px-2 py-1 text-sm font-semibold" role="note">{t("sandbox_banner")}</span>
        <div className="flex items-center gap-3">
          <LanguageSelector />
          <button onClick={logout} className="rounded border px-3 py-1">{t("logout")}</button>
        </div>
      </header>
      <main className="mx-auto max-w-4xl p-4">
        <h1 className="text-2xl font-bold">{t("welcome")}, {user?.full_name}</h1>
        {biz.isLoading && <p>{t("loading")}</p>}
        {biz.data && (
          <section className="mt-4 rounded-xl bg-white p-6 shadow" aria-label="business">
            <h2 className="text-xl font-semibold">{biz.data.name}</h2>
            <p>{biz.data.currency} · {biz.data.default_language}</p>
            <p className="mt-2 text-slate-600">{t("phase1_note")}</p>
            <p className="mt-2 text-sm text-slate-500">
              API: {health.data?.status ?? "…"} · Role: {user?.role}
            </p>
          </section>
        )}
        {biz.isError && <p role="alert" className="text-red-700">{t("error_generic")}</p>}
      </main>
    </div>
  );
}
