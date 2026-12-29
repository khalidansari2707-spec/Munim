import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "../i18n/en.json";
import hi from "../i18n/hi.json";
import mr from "../i18n/mr.json";

if (!i18n.isInitialized) {
  i18n.use(initReactI18next).init({
    resources: {
      en: { translation: en },
      hi: { translation: hi },
      mr: { translation: mr },
    },
    lng: "en",
    fallbackLng: "en",
    interpolation: { escapeValue: false },
  });
}

vi.mock("../store/auth", () => ({
  useAuth: () => ({ user: { full_name: "Demo Owner", role: "owner" } }),
}));

vi.mock("../api/client", () => ({
  api: {
    summary: vi.fn().mockResolvedValue({
      period: "week",
      date_from: "2026-12-28",
      date_to: "2026-12-29",
      total_sales: 17000,
      total_purchase: 10000,
      paid_supplier_payments: 8000,
      cash_purchases: 2000,
      total_expenses: 4000,
      total_sale_profit: 3000,
      net_earning: -1000,
      net_cash: 3000,
      supplier_dues: 9500,
      sales_without_profit_count: 1,
      pending_approvals: 2,
      mock_paid_total: 8000,
    }),
    budgetStatus: vi.fn().mockResolvedValue({ configured: false }),
    invoices: vi.fn().mockResolvedValue([]),
    weeklySpend: vi.fn().mockResolvedValue([]),
    pnl: vi.fn().mockResolvedValue({ expenses_by_category: {} }),
    alerts: vi.fn().mockResolvedValue({ alerts: [], count: 0 }),
  },
}));

import Dashboard from "./Dashboard";

describe("Dashboard cards", () => {
  it("renders the 6 cards and does NOT render Net cash card or formula", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <Dashboard />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("card-total-sale").textContent).toContain("17,000");
    });

    expect(screen.getByTestId("card-total-purchase").textContent).toContain("10,000");
    expect(screen.getByTestId("card-shop-expense").textContent).toContain("4,000");
    expect(screen.getByTestId("card-profit-from-sale").textContent).toContain("3,000");
    expect(screen.getByTestId("card-net-earning").textContent).toContain("-1,000");
    expect(screen.getByTestId("card-supplier-dues").textContent).toContain("9,500");

    expect(screen.queryByTestId("card-net-cash")).toBeNull();
    expect(screen.queryByText(/Net cash/i)).toBeNull();
    expect(screen.queryByText(/Sale − Purchase − Shop expense/i)).toBeNull();

    // Ensure labels are removed from en/hi/mr bundles too
    for (const bundle of [en, hi, mr] as Record<string, string>[]) {
      expect("net_cash" in bundle).toBe(false);
      expect("net_cash_formula" in bundle).toBe(false);
    }
  });
});
