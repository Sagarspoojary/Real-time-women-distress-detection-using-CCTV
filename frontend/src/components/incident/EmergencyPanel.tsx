import React from "react";
import { 
  FiPhoneCall, 
  FiUsers, 
  FiDownload, 
  FiShare2, 
  FiFileText,
  FiRefreshCw
} from "react-icons/fi";
import toast from "react-hot-toast";

interface EmergencyPanelProps {
  onExportReport: () => void;
  onDownloadEvidence: () => void;
  onDispatchTeam?: () => void;
  onShareLog?: () => void;
  dispatching?: boolean;
  emergencyPhone?: string;
}

const EmergencyPanel: React.FC<EmergencyPanelProps> = ({
  onExportReport,
  onDownloadEvidence,
  onDispatchTeam,
  onShareLog,
  dispatching = false,
  emergencyPhone = "112",
}) => {
  const handleCallEmergency = () => {
    toast.success(`Initiating call to Emergency Helpline (${emergencyPhone})`);
    window.location.href = `tel:${emergencyPhone}`;
  };

  return (
    <div className="glass-panel p-4 rounded-xl border border-red-500/10 bg-red-950/5 flex flex-col gap-3 select-none">
      <h3 className="font-extrabold text-[10px] uppercase tracking-wider text-red-400 flex items-center gap-1.5">
        <FiPhoneCall /> Emergency Action Terminal
      </h3>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 w-full">
        {/* Call Emergency */}
        <button
          type="button"
          onClick={handleCallEmergency}
          className="flex items-center justify-center gap-2 px-3 py-2 bg-red-950/40 border border-red-500/30 hover:bg-red-900/50 text-red-200 text-xs font-bold rounded-lg cursor-pointer uppercase tracking-wider transition-all"
          title={`Call Emergency Services (${emergencyPhone})`}
        >
          <FiPhoneCall /> Call {emergencyPhone}
        </button>

        {/* Dispatch Team (Email + SMS) */}
        <button
          type="button"
          onClick={onDispatchTeam}
          disabled={!onDispatchTeam || dispatching}
          className={`flex items-center justify-center gap-2 px-3 py-2 border text-xs font-bold rounded-lg uppercase tracking-wider transition-all ${
            !onDispatchTeam || dispatching
              ? "bg-slate-900 border-slate-800 text-slate-500 cursor-not-allowed"
              : "bg-amber-950/40 border-amber-500/30 hover:bg-amber-900/50 text-amber-200 cursor-pointer"
          }`}
          title="Send Emergency Email & SMS Alert to configured contacts"
        >
          {dispatching ? (
            <>
              <FiRefreshCw className="animate-spin" /> Dispatching...
            </>
          ) : (
            <>
              <FiUsers /> Dispatch Alert
            </>
          )}
        </button>

        {/* Export Report */}
        <button
          type="button"
          onClick={onExportReport}
          className="flex items-center justify-center gap-2 px-3 py-2 bg-slate-900 border border-slate-800 hover:border-slate-700 hover:bg-slate-900/80 text-white text-xs font-bold rounded-lg cursor-pointer uppercase tracking-wider transition-all"
        >
          <FiFileText /> Export Report
        </button>

        {/* Download Evidence */}
        <button
          type="button"
          onClick={onDownloadEvidence}
          className="flex items-center justify-center gap-2 px-3 py-2 bg-slate-900 border border-slate-800 hover:border-slate-700 hover:bg-slate-900/80 text-white text-xs font-bold rounded-lg cursor-pointer uppercase tracking-wider transition-all"
        >
          <FiDownload /> Download Video
        </button>

        {/* Share Incident */}
        <button
          type="button"
          onClick={onShareLog}
          disabled={!onShareLog}
          className={`flex items-center justify-center gap-2 px-3 py-2 border text-xs font-bold rounded-lg uppercase tracking-wider transition-all ${
            !onShareLog
              ? "bg-slate-900 border-slate-800 text-slate-500 cursor-not-allowed"
              : "bg-cyan-950/40 border-cyan-500/30 hover:bg-cyan-900/50 text-cyan-200 cursor-pointer"
          }`}
          title="Share or copy incident details and GPS location"
        >
          <FiShare2 /> Share Log
        </button>
      </div>
    </div>
  );
};

export default EmergencyPanel;
