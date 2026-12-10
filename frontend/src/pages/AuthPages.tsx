import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { useAuth } from "../store/auth";
import LanguageSelector from "../components/LanguageSelector";

function Shell({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation();
  return (
    <main className="min-h-screen flex items-center justify-center bg-gradient-to-br from-emerald-950 via-teal-900 to-slate-900 p-4">
      <div className="w-full max-w-md rounded-3xl bg-white p-8 shadow-2xl animate-fadein">
        <div className="flex items-start justify-between">
          <div>
            <h1 className="text-3xl font-bold">{t("app_name")}</h1>
            <p className="text-slate-600">{t("tagline")}</p>
          </div>
          <LanguageSelector />
        </div>
        {children}
      </div>
    </main>
  );
}

const inputCls = "w-full rounded border px-3 py-2 text-lg";

export function LoginPage() {
  const { t } = useTranslation();
  const { login } = useAuth();
  const nav = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try { await login(email, password); nav("/"); }
    catch (err) { setError(err instanceof Error ? err.message : t("error_generic")); }
  }

  return (
    <Shell>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <label className="block">{t("email")}
          <input className={inputCls} type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        </label>
        <label className="block">{t("password")}
          <input className={inputCls} type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
        </label>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        <button className="w-full rounded bg-emerald-700 py-2 text-lg text-white" type="submit">{t("login")}</button>
      </form>
      <p className="mt-4">{t("no_account")} <Link className="text-emerald-800 underline" to="/register">{t("register")}</Link></p>
    </Shell>
  );
}

export function RegisterPage() {
  const { t, i18n } = useTranslation();
  const { register } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ email: "", password: "", full_name: "", business_name: "" });
  const [error, setError] = useState("");
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    try { await register({ ...f, preferred_language: i18n.language }); nav("/"); }
    catch (err) { setError(err instanceof Error ? err.message : t("error_generic")); }
  }

  return (
    <Shell>
      <form onSubmit={submit} className="mt-6 space-y-4">
        <label className="block">{t("full_name")}<input className={inputCls} required value={f.full_name} onChange={set("full_name")} autoComplete="name" /></label>
        <label className="block">{t("business_name")}<input className={inputCls} required value={f.business_name} onChange={set("business_name")} /></label>
        <label className="block">{t("email")}<input className={inputCls} type="email" required value={f.email} onChange={set("email")} autoComplete="email" /></label>
        <label className="block">{t("password")}<input className={inputCls} type="password" required minLength={8} value={f.password} onChange={set("password")} autoComplete="new-password" /></label>
        {error && <p role="alert" className="text-red-700">{error}</p>}
        <button className="w-full rounded bg-emerald-700 py-2 text-lg text-white" type="submit">{t("register")}</button>
      </form>
      <p className="mt-4">{t("have_account")} <Link className="text-emerald-800 underline" to="/login">{t("login")}</Link></p>
    </Shell>
  );
}
