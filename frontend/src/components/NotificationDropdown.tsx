import React, { useRef, useEffect } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Link, useNavigate } from "react-router-dom";
import { FiBell, FiAlertCircle, FiCheckCircle } from "react-icons/fi";
import { useDashboard } from "../contexts/DashboardContext";
import toast from "react-hot-toast";

interface NotificationDropdownProps {
  isOpen: boolean;
  onClose: () => void;
}

function formatRelativeTime(iso: string): string {
  const ms = Date.now() - new Date(iso).getTime();
  if (Number.isNaN(ms) || ms < 0) return "Just now";
  const mins = Math.floor(ms / 60000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

const NotificationDropdown: React.FC<NotificationDropdownProps> = ({ isOpen, onClose }) => {
  const dropdownRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { notifications, unreadCount, markNotificationRead, clearAllNotifications } = useDashboard();

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        onClose();
      }
    };
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isOpen, onClose]);

  const recentNotifications = notifications.slice(0, 8);

  return (
    <AnimatePresence>
      {isOpen && (
        <motion.div
          ref={dropdownRef}
          initial={{ opacity: 0, y: 15 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 15 }}
          transition={{ duration: 0.2 }}
          className="absolute right-0 mt-3 w-80 glass-panel border border-slate-800 rounded-xl shadow-2xl z-50 overflow-hidden"
        >
          {/* Header */}
          <div className="px-4 py-3 border-b border-slate-800/80 bg-slate-900/30 flex justify-between items-center">
            <h4 className="font-bold text-xs uppercase tracking-wider text-white flex items-center gap-2">
              <FiBell className="text-cyan-400" /> Notifications {unreadCount > 0 && `(${unreadCount})`}
            </h4>
            {notifications.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  clearAllNotifications();
                  toast.success("Notifications cleared.");
                }}
                className="text-[10px] font-bold text-cyan-400 hover:text-cyan-300 uppercase transition-colors cursor-pointer"
              >
                Clear All
              </button>
            )}
          </div>

          {/* List */}
          <div className="max-h-64 overflow-y-auto divide-y divide-slate-900/85">
            {recentNotifications.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No active incident notifications.
              </div>
            ) : (
              recentNotifications.map((notif) => {
                const isDanger = notif.severity === "Critical" || notif.severity === "Emergency";
                return (
                  <button
                    key={notif.id}
                    type="button"
                    onClick={() => {
                      markNotificationRead(notif.id);
                      onClose();
                      navigate("/dashboard/notifications");
                    }}
                    className={`w-full text-left p-4 hover:bg-slate-950/30 transition-all flex gap-3 cursor-pointer ${
                      notif.unread ? "bg-cyan-950/10" : ""
                    }`}
                  >
                    <div
                      className={`mt-0.5 p-1.5 rounded-lg border flex-shrink-0 ${
                        isDanger
                          ? "bg-red-950/20 border-red-500/20 text-red-400"
                          : "bg-cyan-950/20 border-cyan-500/20 text-cyan-400"
                      }`}
                    >
                      {isDanger ? <FiAlertCircle /> : <FiCheckCircle />}
                    </div>
                    <div className="flex-grow min-w-0">
                      <div className="flex justify-between items-start gap-2">
                        <h5 className="text-xs font-bold text-slate-100 truncate">
                          {isDanger ? "Threat Alert" : "Scan Completed"} — {notif.videoName}
                        </h5>
                        <span className="text-[9px] font-semibold text-slate-500 flex-shrink-0">
                          {formatRelativeTime(notif.timestamp)}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-400 mt-0.5 leading-relaxed line-clamp-2">
                        {notif.desc}
                      </p>
                    </div>
                  </button>
                );
              })
            )}
          </div>

          {/* Footer link */}
          <Link
            to="/dashboard/notifications"
            onClick={onClose}
            className="block text-center py-2 bg-slate-900/50 border-t border-slate-800 hover:bg-slate-900 text-[11px] font-bold text-slate-400 hover:text-white transition-colors"
          >
            Open Alerts Hub
          </Link>
        </motion.div>
      )}
    </AnimatePresence>
  );
};

export default NotificationDropdown;
