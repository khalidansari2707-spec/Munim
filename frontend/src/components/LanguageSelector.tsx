import { useTranslation } from "react-i18next";
import { setLanguage } from "../i18n";

export default function LanguageSelector() {
  const { t, i18n } = useTranslation();
  return (
    <label className="flex items-center gap-2 text-sm">
      <span>{t("language")}</span>
      <select
        aria-label={t("language")}
        className="rounded border px-2 py-1"
        value={i18n.language}
        onChange={(e) => setLanguage(e.target.value)}
      >
        <option value="en">English</option>
        <option value="hi">हिन्दी</option>
        <option value="mr">मराठी</option>
      </select>
    </label>
  );
}
