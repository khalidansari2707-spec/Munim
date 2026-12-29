import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import en from "../i18n/en.json";
import AutoPayReceiptModal, { type ReceiptTxn } from "./AutoPayReceiptModal";

if (!i18n.isInitialized) {
  i18n.use(initReactI18next).init({
    resources: { en: { translation: en } },
    lng: "en",
    fallbackLng: "en",
    interpolation: { escapeValue: false },
  });
}

const sampleTxn: ReceiptTxn = {
  id: "txn-1",
  payment_id: "pay-1",
  invoice_id: "inv-1",
  invoice_number: "INV-DEMO-101",
  supplier_name: "Pacific Wholesale Foods",
  sandbox_txn_id: "SBX-AUTO-123456ABCDEF",
  status: "simulated_success",
  amount: 5000,
  simulated_at: "2026-12-29T09:15:00Z",
  auto_paid: true,
  destination: {
    source: "saved_verified",
    label: "SAVED verified supplier account/UPI",
    account_number_masked: "****9012",
    ifsc: "SBIN0123456",
    upi_id: "pacific@okaxis",
  },
};

describe("AutoPayReceiptModal", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("shows AUTO-PAY TEST MODE banner, ticks all 8 steps, shows receipt, and never calls fetch/simulate", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const onClose = vi.fn();

    render(<AutoPayReceiptModal txn={sampleTxn} onClose={onClose} stepDelayMs={100} />);

    // Required label
    expect(screen.getByTestId("autopay-banner").textContent).toContain(
      "AUTO-PAY - TEST MODE - no real money"
    );
    // Receipt hidden until steps finish
    expect(screen.queryByTestId("autopay-receipt")).toBeNull();

    // Advance through all 8 steps
    act(() => {
      vi.advanceTimersByTime(850);
    });

    const receipt = screen.getByTestId("autopay-receipt");
    expect(receipt.textContent).toContain("Pacific Wholesale Foods");
    expect(receipt.textContent).toContain("INV-DEMO-101");
    expect(receipt.textContent).toContain("5,000");
    expect(receipt.textContent).toContain("****9012");
    expect(receipt.textContent).toContain("pacific@okaxis");
    expect(receipt.textContent).toContain("SBX-AUTO-123456ABCDEF");
    expect(receipt.textContent).toContain("IST");

    // All 8 step items ticked
    for (let i = 0; i < 8; i++) {
      expect(screen.getByTestId(`ap-step-${i}`).textContent).toContain("✅");
    }

    // Replay resets checklist and re-runs cleanly
    fireEvent.click(screen.getByRole("button", { name: /replay/i }));
    expect(screen.queryByTestId("autopay-receipt")).toBeNull();
    act(() => {
      vi.advanceTimersByTime(850);
    });
    expect(screen.getByTestId("autopay-receipt")).toBeTruthy();

    // Strictly read-only: NEVER calls fetch or simulate
    expect(fetchSpy).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: /close/i }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
