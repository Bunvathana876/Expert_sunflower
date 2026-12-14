import { openDB, type DBSchema, type IDBPDatabase } from "idb";
import type { Answer } from "@/types/api";

export interface PendingDiagnosisItem {
  id: string; // Unique client-generated UUID
  createdAt: number;
  locale: string;
  answers: Record<number, Answer>;
  ownerId?: number;
  photoBase64?: string; // Stored offline base64 image
  notes?: string;
  status: "pending" | "syncing" | "failed";
  retryCount: number;
  errorMessage?: string;
}

interface SunflowerDB extends DBSchema {
  pending_diagnoses: {
    key: string;
    value: PendingDiagnosisItem;
    indexes: {
      "by-status": string;
      "by-created": number;
    };
  };
}

const DB_NAME = "sunflower-offline-db";
const DB_VERSION = 1;
export const OFFLINE_QUEUE_CHANGED = "sunflower-offline-queue-changed";

function notifyQueueChanged(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(OFFLINE_QUEUE_CHANGED));
  }
}

let dbPromise: Promise<IDBPDatabase<SunflowerDB>> | null = null;

function getDB(): Promise<IDBPDatabase<SunflowerDB>> {
  if (!dbPromise) {
    dbPromise = openDB<SunflowerDB>(DB_NAME, DB_VERSION, {
      upgrade(db) {
        if (!db.objectStoreNames.contains("pending_diagnoses")) {
          const store = db.createObjectStore("pending_diagnoses", {
            keyPath: "id",
          });
          store.createIndex("by-status", "status");
          store.createIndex("by-created", "createdAt");
        }
      },
    });
  }
  return dbPromise;
}

/** Enqueue a diagnosis session for later synchronization */
export async function enqueueOfflineDiagnosis(
  payload: Omit<PendingDiagnosisItem, "id" | "createdAt" | "status" | "retryCount">,
): Promise<PendingDiagnosisItem> {
  const db = await getDB();
  const item: PendingDiagnosisItem = {
    ...payload,
    id:
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `offline_${Date.now()}_${Math.random().toString(36).substring(2, 9)}`,
    createdAt: Date.now(),
    status: "pending",
    retryCount: 0,
  };

  await db.put("pending_diagnoses", item);
  notifyQueueChanged();
  return item;
}

/** Retrieve all unsynced items, including interrupted and failed attempts */
export async function getPendingDiagnoses(): Promise<PendingDiagnosisItem[]> {
  const db = await getDB();
  return db.getAllFromIndex("pending_diagnoses", "by-created");
}

/** Get total count of unsynced items */
export async function getPendingCount(ownerId?: number): Promise<number> {
  const db = await getDB();
  if (ownerId === undefined) {
    return db.count("pending_diagnoses");
  }
  const items = await getPendingDiagnoses();
  return items.filter((item) => item.ownerId === undefined || item.ownerId === ownerId).length;
}

/** Count records saved before account ownership was recorded. */
export async function getUnownedCount(): Promise<number> {
  const items = await getPendingDiagnoses();
  return items.filter((item) => item.ownerId === undefined).length;
}

/** Assign older unowned records only after the user chooses the current account. */
export async function claimUnownedDiagnoses(ownerId: number): Promise<void> {
  const db = await getDB();
  const items = await getPendingDiagnoses();
  for (const item of items) {
    if (item.ownerId === undefined) {
      await db.put("pending_diagnoses", { ...item, ownerId });
    }
  }
  notifyQueueChanged();
}

/** Mark an item status (e.g. syncing or failed) */
export async function updateDiagnosisStatus(
  id: string,
  status: PendingDiagnosisItem["status"],
  errorMessage?: string,
): Promise<void> {
  const db = await getDB();
  const item = await db.get("pending_diagnoses", id);
  if (item) {
    item.status = status;
    if (status === "syncing") {
      item.retryCount += 1;
      delete item.errorMessage;
    } else if (errorMessage) {
      item.errorMessage = errorMessage;
    }
    await db.put("pending_diagnoses", item);
  }
}

/** Remove an item once successfully synced to the backend */
export async function removeSyncedDiagnosis(id: string): Promise<void> {
  const db = await getDB();
  await db.delete("pending_diagnoses", id);
  notifyQueueChanged();
}

/** Clear all stored offline data */
export async function clearAllPendingDiagnoses(): Promise<void> {
  const db = await getDB();
  await db.clear("pending_diagnoses");
  notifyQueueChanged();
}
