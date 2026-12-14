import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { OfflineBanner } from "../OfflineBanner";
import { useOfflineSync } from "@/hooks/useOfflineSync";
import "@/i18n";

vi.mock("@/hooks/useOfflineSync", () => ({ useOfflineSync: vi.fn() }));

afterEach(() => vi.restoreAllMocks());

it("requires confirmation before claiming diagnoses without an account", () => {
  const claimUnowned = vi.fn().mockResolvedValue(undefined);
  vi.mocked(useOfflineSync).mockReturnValue({
    isOnline: true,
    canSync: true,
    pendingCount: 1,
    unownedCount: 1,
    isSyncing: false,
    lastSyncError: null,
    syncPendingData: vi.fn(),
    claimUnowned,
  });
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);

  render(<OfflineBanner />);
  const button = screen.getByRole("button", { name: "Claim saved diagnoses" });
  fireEvent.click(button);
  expect(confirm).toHaveBeenCalled();
  expect(claimUnowned).not.toHaveBeenCalled();

  confirm.mockReturnValue(true);
  fireEvent.click(button);
  expect(claimUnowned).toHaveBeenCalledOnce();
});
