import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useOfflineSync } from "../useOfflineSync";
import { useAuth } from "@/features/auth/context";
import { submitDiagnosis } from "@/features/diagnosis/api";
import {
  getPendingCount,
  getUnownedCount,
  claimUnownedDiagnoses,
  getPendingDiagnoses,
  removeSyncedDiagnosis,
  updateDiagnosisStatus,
  type PendingDiagnosisItem,
} from "@/lib/offlineQueue";

vi.mock("@/features/auth/context", () => ({ useAuth: vi.fn() }));
vi.mock("@/features/diagnosis/api", () => ({ submitDiagnosis: vi.fn() }));
vi.mock("@/lib/offlineQueue", () => ({
  OFFLINE_QUEUE_CHANGED: "sunflower-offline-queue-changed",
  getPendingCount: vi.fn(),
  getUnownedCount: vi.fn(),
  claimUnownedDiagnoses: vi.fn(),
  getPendingDiagnoses: vi.fn(),
  removeSyncedDiagnosis: vi.fn(),
  updateDiagnosisStatus: vi.fn(),
}));

const savedItem: PendingDiagnosisItem = {
  id: "offline-123",
  createdAt: 1,
  locale: "en",
  answers: { 7: "yes" },
  status: "syncing",
  retryCount: 1,
  ownerId: 5,
};
const unownedItem: PendingDiagnosisItem = { ...savedItem };
delete unownedItem.ownerId;

const queryClient = new QueryClient();
function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}

describe("useOfflineSync", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(useAuth).mockReturnValue({
      isAuthenticated: true,
      isLoading: false,
      user: { id: 5 },
    } as ReturnType<typeof useAuth>);
    vi.mocked(getPendingCount).mockResolvedValue(1);
    vi.mocked(getUnownedCount).mockResolvedValue(0);
    vi.mocked(claimUnownedDiagnoses).mockResolvedValue(undefined);
    vi.mocked(getPendingDiagnoses).mockResolvedValue([savedItem]);
    vi.mocked(updateDiagnosisStatus).mockResolvedValue(undefined);
    vi.mocked(removeSyncedDiagnosis).mockResolvedValue(undefined);
  });

  it("retries an interrupted submission on startup using its stable request ID", async () => {
    vi.mocked(submitDiagnosis).mockResolvedValue({} as Awaited<ReturnType<typeof submitDiagnosis>>);

    renderHook(() => useOfflineSync(), { wrapper });

    await waitFor(() => expect(removeSyncedDiagnosis).toHaveBeenCalledWith(savedItem.id));
    expect(updateDiagnosisStatus).toHaveBeenCalledWith(savedItem.id, "syncing");
    expect(submitDiagnosis).toHaveBeenCalledWith(savedItem.answers, savedItem.locale, savedItem.id);
  });

  it("keeps a failed submission available for a manual retry", async () => {
    vi.mocked(submitDiagnosis)
      .mockRejectedValueOnce(new Error("Network unavailable"))
      .mockResolvedValue({} as Awaited<ReturnType<typeof submitDiagnosis>>);

    const { result } = renderHook(() => useOfflineSync(), { wrapper });
    await waitFor(() => {
      expect(updateDiagnosisStatus).toHaveBeenCalledWith(
        savedItem.id,
        "failed",
        "Network unavailable",
      );
      expect(result.current.isSyncing).toBe(false);
    });
    expect(removeSyncedDiagnosis).not.toHaveBeenCalled();

    await act(async () => result.current.syncPendingData());
    expect(submitDiagnosis).toHaveBeenCalledTimes(2);
    expect(removeSyncedDiagnosis).toHaveBeenCalledWith(savedItem.id);
  });

  it("waits for account restoration before retrying saved data", async () => {
    let authState = {
      isAuthenticated: false,
      isLoading: true,
      user: null as { id: number } | null,
    };
    vi.mocked(useAuth).mockImplementation(() => authState as ReturnType<typeof useAuth>);
    vi.mocked(submitDiagnosis).mockResolvedValue({} as Awaited<ReturnType<typeof submitDiagnosis>>);

    const { rerender, result } = renderHook(() => useOfflineSync(), { wrapper });
    expect(result.current.canSync).toBe(false);
    expect(submitDiagnosis).not.toHaveBeenCalled();

    authState = { isAuthenticated: true, isLoading: false, user: { id: 5 } };
    rerender();
    await waitFor(() => expect(removeSyncedDiagnosis).toHaveBeenCalledWith(savedItem.id));
  });

  it("does not upload a diagnosis saved by a different account", async () => {
    vi.mocked(getPendingDiagnoses).mockResolvedValue([{ ...savedItem, ownerId: 42 }]);

    renderHook(() => useOfflineSync(), { wrapper });

    await waitFor(() => expect(getPendingDiagnoses).toHaveBeenCalled());
    expect(submitDiagnosis).not.toHaveBeenCalled();
  });

  it("does not auto-upload an older diagnosis without an owner", async () => {
    vi.mocked(getPendingDiagnoses).mockResolvedValue([unownedItem]);
    vi.mocked(getUnownedCount).mockResolvedValue(1);

    const { result } = renderHook(() => useOfflineSync(), { wrapper });

    await waitFor(() => expect(result.current.unownedCount).toBe(1));
    expect(submitDiagnosis).not.toHaveBeenCalled();
  });

  it("syncs an older diagnosis only after it is claimed for this account", async () => {
    vi.mocked(getPendingDiagnoses).mockResolvedValue([unownedItem]);
    vi.mocked(getUnownedCount).mockResolvedValue(1);
    vi.mocked(claimUnownedDiagnoses).mockImplementation(async () => {
      vi.mocked(getPendingDiagnoses).mockResolvedValue([{ ...savedItem, ownerId: 5 }]);
    });
    vi.mocked(submitDiagnosis).mockResolvedValue({} as Awaited<ReturnType<typeof submitDiagnosis>>);

    const { result } = renderHook(() => useOfflineSync(), { wrapper });
    await waitFor(() => expect(result.current.unownedCount).toBe(1));
    await waitFor(() => expect(result.current.isSyncing).toBe(false));
    expect(submitDiagnosis).not.toHaveBeenCalled();

    await act(async () => result.current.claimUnowned());

    expect(claimUnownedDiagnoses).toHaveBeenCalledWith(5);
    expect(removeSyncedDiagnosis).toHaveBeenCalledWith(savedItem.id);
  });
});
