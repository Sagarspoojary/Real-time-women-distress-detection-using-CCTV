import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from "react";
import toast from "react-hot-toast";
import { API_BASE_URL, fetchHistory } from "../services/api";

export interface NotificationIncidentItem {
  id: string;
  videoName: string;
  timestamp: string;
  severity: "Info" | "Low" | "Medium" | "High" | "Critical" | "Emergency";
  status: "Active" | "Reviewing" | "Resolved";
  desc: string;
  unread: boolean;
  modelData: any;
}

interface DashboardContextType {
  sidebarExpanded: boolean;
  toggleSidebar: () => void;
  mobileOpen: boolean;
  setMobileOpen: (open: boolean) => void;
  toggleMobileSidebar: () => void;
  notifications: NotificationIncidentItem[];
  unreadCount: number;
  wsConnected: boolean;
  refreshNotifications: () => Promise<void>;
  markNotificationRead: (id: string) => void;
  markAllNotificationsRead: () => void;
  clearAllNotifications: () => void;
  removeNotification: (id: string) => void;
}

const DashboardContext = createContext<DashboardContextType | undefined>(undefined);

const READ_STATUS_KEY = "distress_ai_read_status";
const CLEARED_IDS_KEY = "distress_ai_cleared_notifications";
const LOCAL_HISTORY_KEY = "distress_ai_history";

function mapRawToNotification(
  item: any,
  readStatuses: Record<string, boolean>
): NotificationIncidentItem {
  const m1Pred = String(item.model1?.prediction || "").toLowerCase();
  const m2Pred = String(item.model2?.prediction || "").toLowerCase();
  const statusStr = String(item.status || "").toLowerCase();
  const isAnomaly =
    m1Pred === "violence" ||
    m1Pred === "assault" ||
    ["punching", "violence", "fall", "sos"].includes(m2Pred) ||
    statusStr === "distress detected";

  const severity: NotificationIncidentItem["severity"] = isAnomaly ? "Critical" : "Low";
  const status: NotificationIncidentItem["status"] = isAnomaly ? "Active" : "Resolved";
  const conf = item.model1?.confidence ?? item.model2?.confidence ?? 0;
  const predLabel = item.model1?.prediction || item.model2?.prediction || "Anomaly";
  const desc = isAnomaly
    ? `${predLabel} detected with ${conf}% confidence (${item.videoName || "Surveillance Feed"}).`
    : "Surveillance scanning completed. Bounding box tracks registered clear.";

  return {
    id: String(item.id),
    videoName: item.videoName || "Surveillance Feed",
    timestamp: item.timestamp || new Date().toISOString(),
    severity,
    status,
    desc,
    unread: readStatuses[item.id] === undefined ? true : readStatuses[item.id],
    modelData: item,
  };
}

export const DashboardProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [sidebarExpanded, setSidebarExpanded] = useState(true);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationIncidentItem[]>([]);
  const [wsConnected, setWsConnected] = useState(false);
  const seenWsIncidentsRef = useRef<Set<string>>(new Set());

  const toggleSidebar = () => {
    setSidebarExpanded((prev) => !prev);
  };

  const toggleMobileSidebar = () => {
    setMobileOpen((prev) => !prev);
  };

  const refreshNotifications = useCallback(async () => {
    try {
      const localLogs: any[] = JSON.parse(localStorage.getItem(LOCAL_HISTORY_KEY) || "[]");
      const readStatuses: Record<string, boolean> = JSON.parse(localStorage.getItem(READ_STATUS_KEY) || "{}");
      const clearedIds: Set<string> = new Set(JSON.parse(localStorage.getItem(CLEARED_IDS_KEY) || "[]"));

      let backendLogs: any[] = [];
      try {
        const fetched = await fetchHistory(0, 100);
        if (Array.isArray(fetched)) {
          backendLogs = fetched;
        }
      } catch {
        // Backend offline — fall back to localStorage silently
      }

      const merged: any[] = [...backendLogs];
      const seenIds = new Set(backendLogs.map((x) => String(x.id)));
      for (const localItem of localLogs) {
        if (localItem?.id && !seenIds.has(String(localItem.id))) {
          merged.push(localItem);
          seenIds.add(String(localItem.id));
        }
      }

      merged.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());

      const mapped = merged
        .filter((item) => item?.id && !clearedIds.has(String(item.id)))
        .map((item) => mapRawToNotification(item, readStatuses));

      setNotifications(mapped);
    } catch (err) {
      console.error("Failed to refresh notifications", err);
    }
  }, []);

  useEffect(() => {
    refreshNotifications();

    let ws: WebSocket | null = null;
    let reconnectTimeout: ReturnType<typeof setTimeout>;
    let isMounted = true;
    let reconnectAttempts = 0;

    const connectWebSocket = () => {
      try {
        const wsUrl = API_BASE_URL.replace(/^http/, "ws") + "/api/v1/ws/alerts";
        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
          if (isMounted) {
            setWsConnected(true);
            reconnectAttempts = 0;
          }
        };

        ws.onmessage = (event) => {
          if (!isMounted) return;
          try {
            const data = JSON.parse(event.data);
            if (data.type === "NEW_INCIDENT" && data.incident_id) {
              const incId = String(data.incident_id);
              if (!seenWsIncidentsRef.current.has(incId)) {
                seenWsIncidentsRef.current.add(incId);
                toast.error(`Emergency Alert Detected (${incId})`, { duration: 5000 });
              }
              refreshNotifications();
            }
          } catch {
            // Ignore malformed WS payloads
          }
        };

        ws.onclose = () => {
          if (isMounted) {
            setWsConnected(false);
            const delay = Math.min(1000 * Math.pow(2, reconnectAttempts), 15000);
            reconnectAttempts++;
            reconnectTimeout = setTimeout(connectWebSocket, delay);
          }
        };

        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        // Ignore WS connection errors in unsupported environments
      }
    };

    connectWebSocket();

    return () => {
      isMounted = false;
      if (reconnectTimeout) clearTimeout(reconnectTimeout);
      if (ws) {
        ws.onclose = null;
        ws.close();
      }
    };
  }, [refreshNotifications]);

  const markNotificationRead = useCallback((id: string) => {
    const readStatuses = JSON.parse(localStorage.getItem(READ_STATUS_KEY) || "{}");
    readStatuses[id] = false;
    localStorage.setItem(READ_STATUS_KEY, JSON.stringify(readStatuses));
    setNotifications((prev) =>
      prev.map((inc) => (inc.id === id ? { ...inc, unread: false } : inc))
    );
  }, []);

  const markAllNotificationsRead = useCallback(() => {
    const readStatuses = JSON.parse(localStorage.getItem(READ_STATUS_KEY) || "{}");
    setNotifications((prev) => {
      prev.forEach((inc) => {
        readStatuses[inc.id] = false;
      });
      localStorage.setItem(READ_STATUS_KEY, JSON.stringify(readStatuses));
      return prev.map((inc) => ({ ...inc, unread: false }));
    });
  }, []);

  const clearAllNotifications = useCallback(() => {
    const clearedIds: string[] = JSON.parse(localStorage.getItem(CLEARED_IDS_KEY) || "[]");
    const clearedSet = new Set(clearedIds);
    setNotifications((prev) => {
      prev.forEach((inc) => clearedSet.add(inc.id));
      localStorage.setItem(CLEARED_IDS_KEY, JSON.stringify(Array.from(clearedSet)));
      return [];
    });
  }, []);

  const removeNotification = useCallback((id: string) => {
    try {
      const logs = JSON.parse(localStorage.getItem(LOCAL_HISTORY_KEY) || "[]");
      localStorage.setItem(
        LOCAL_HISTORY_KEY,
        JSON.stringify(logs.filter((x: any) => String(x.id) !== id))
      );
      const readStatuses = JSON.parse(localStorage.getItem(READ_STATUS_KEY) || "{}");
      delete readStatuses[id];
      localStorage.setItem(READ_STATUS_KEY, JSON.stringify(readStatuses));

      const clearedIds: string[] = JSON.parse(localStorage.getItem(CLEARED_IDS_KEY) || "[]");
      if (!clearedIds.includes(id)) {
        clearedIds.push(id);
        localStorage.setItem(CLEARED_IDS_KEY, JSON.stringify(clearedIds));
      }
      setNotifications((prev) => prev.filter((x) => x.id !== id));
    } catch (err) {
      console.error("Failed to remove notification", err);
    }
  }, []);

  const unreadCount = notifications.filter((n) => n.unread).length;

  return (
    <DashboardContext.Provider
      value={{
        sidebarExpanded,
        toggleSidebar,
        mobileOpen,
        setMobileOpen,
        toggleMobileSidebar,
        notifications,
        unreadCount,
        wsConnected,
        refreshNotifications,
        markNotificationRead,
        markAllNotificationsRead,
        clearAllNotifications,
        removeNotification,
      }}
    >
      {children}
    </DashboardContext.Provider>
  );
};

export const useDashboard = () => {
  const context = useContext(DashboardContext);
  if (context === undefined) {
    throw new Error("useDashboard must be used within a DashboardProvider");
  }
  return context;
};
