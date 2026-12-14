import { useState, useEffect, useCallback, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/features/auth/context";
import {
  getPendingDiagnoses,
  getPendingCount,
  getUnownedCount,
  claimUnownedDiagnoses,
  OFFLINE_QUEUE_CHANGED,
  removeSyncedDiagnosis,
  updateDiagnosisStatus,
  type PendingDiagnosisItem,
} from "@/lib/offlineQueue";
import { submitDiagnosis } from "@/features/diagnosis/api";

export interface OfflineSyncState {
  isOnline: boolean;
  canSync: boolean;
  pendingCount: number;
  unownedCount: number;
  isSyncing: boolean;
  lastSyncError: string | null;
  syncPendingData: () => Promise<void>;
  claimUnowned: () => Promise<void>;
}

export function useOfflineSync(): OfflineSyncState {
  const queryClient = useQueryClient();
  const { isAuthenticated, isLoading, user } = useAuth();
  const userId = user?.id;
  const [isOnline, setIsOnline] = useState<boolean>(
    typeof navigator !== "undefined" ? navigator.onLine : true,
  );
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [unownedCount, setUnownedCount] = useState<number>(0);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [lastSyncError, setLastSyncError] = useState<string | null>(null);
  const syncingRef = useRef(false);

  const refreshCount = useCallback(async () => {
    try {
      const [count, unowned] = await Promise.all([getPendingCount(userId), getUnownedCount()]);
      setPendingCount(count);
      setUnownedCount(unowned);
    } catch {
      // Ignore initial IndexedDB error
    }
  }, [userId]);

  const syncPendingData = useCallback(async () => {
    if (typeof navigator !== "undefined" && !navigator.onLine) return;
    if (isLoading || !isAuthenticated || userId === undefined) return;
    if (syncingRef.current) return;

    syncingRef.current = true;
    setIsSyncing(true);
    setLastSyncError(null);

    try {
      const pendingItems: PendingDiagnosisItem[] = await getPendingDiagnoses();
      if (pendingItems.length === 0) {
        return;
      }

      for (const item of pendingItems) {
        if (item.ownerId !== userId) {
          continue;
        }
        try {
          await updateDiagnosisStatus(item.id, "syncing");

          // Send to FastAPI backend
          await submitDiagnosis(item.answers, item.locale, item.id);

          // Remove on successful sync
          await removeSyncedDiagnosis(item.id);
        } catch (err: unknown) {
          const errMsg = err instanceof Error ? err.message : "Sync failed";
          await updateDiagnosisStatus(item.id, "failed", errMsg);
          setLastSyncError(errMsg);
        }
      }

      // Invalidate relevant React Query caches to show synced history in UI
      await queryClient.invalidateQueries({ queryKey: ["diagnosisHistory"] });
      await queryClient.invalidateQueries({ queryKey: ["diagnosisSession"] });
    } catch (err: unknown) {
      setLastSyncError(err instanceof Error ? err.message : "General sync error");
    } finally {
      syncingRef.current = false;
      setIsSyncing(false);
      await refreshCount();
    }
  }, [isAuthenticated, isLoading, queryClient, refreshCount, userId]);

  const claimUnowned = useCallback(async () => {
    if (userId === undefined || syncingRef.current) return;
    try {
      await claimUnownedDiagnoses(userId);
      await refreshCount();
      await syncPendingData();
    } catch (err: unknown) {
      setLastSyncError(err instanceof Error ? err.message : "Could not claim saved diagnoses");
    }
  }, [refreshCount, syncPendingData, userId]);

  useEffect(() => {
    void refreshCount();
    void syncPendingData();

    const handleOnline = () => {
      setIsOnline(true);
      void syncPendingData();
    };

    const handleOffline = () => {
      setIsOnline(false);
      void refreshCount();
    };

    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);
    window.addEventListener(OFFLINE_QUEUE_CHANGED, refreshCount);

    return () => {
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
      window.removeEventListener(OFFLINE_QUEUE_CHANGED, refreshCount);
    };
  }, [syncPendingData, refreshCount]);

  return {
    isOnline,
    canSync: !isLoading && isAuthenticated,
    pendingCount,
    unownedCount,
    isSyncing,
    lastSyncError,
    syncPendingData,
    claimUnowned,
  };
}
