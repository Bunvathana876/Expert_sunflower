import { describe, expect, it, vi } from "vitest";
import { openDB } from "idb";
import {
  claimUnownedDiagnoses,
  getPendingCount,
  getPendingDiagnoses,
  getUnownedCount,
  updateDiagnosisStatus,
} from "@/lib/offlineQueue";

vi.mock("idb", () => ({ openDB: vi.fn() }));

describe("offline diagnosis queue", () => {
  it("includes failed and interrupted records in the retry list and count", async () => {
    const items = [
      { id: "one", status: "pending" },
      { id: "two", status: "failed", ownerId: 5 },
      { id: "three", status: "syncing", ownerId: 7 },
    ];
    const failedItem = {
      id: "two",
      status: "failed",
      retryCount: 1,
      errorMessage: "Network unavailable",
    };
    const database = {
      getAllFromIndex: vi.fn().mockResolvedValue(items),
      count: vi.fn().mockResolvedValue(items.length),
      get: vi.fn().mockResolvedValue(failedItem),
      put: vi.fn().mockResolvedValue(undefined),
    };
    vi.mocked(openDB).mockResolvedValue(database as unknown as Awaited<ReturnType<typeof openDB>>);

    expect(await getPendingDiagnoses()).toEqual(items);
    expect(await getPendingCount()).toBe(3);
    expect(await getPendingCount(5)).toBe(2);
    expect(await getUnownedCount()).toBe(1);
    expect(database.getAllFromIndex).toHaveBeenCalledWith("pending_diagnoses", "by-created");
    expect(database.count).toHaveBeenCalledWith("pending_diagnoses");

    await updateDiagnosisStatus("two", "syncing");
    expect(failedItem).toMatchObject({ status: "syncing", retryCount: 2 });
    expect(failedItem).not.toHaveProperty("errorMessage");

    await claimUnownedDiagnoses(5);
    expect(database.put).toHaveBeenCalledWith(
      "pending_diagnoses",
      expect.objectContaining({ id: "one", ownerId: 5 }),
    );
    expect(database.put).not.toHaveBeenCalledWith(
      "pending_diagnoses",
      expect.objectContaining({ id: "three", ownerId: 5 }),
    );
  });
});
