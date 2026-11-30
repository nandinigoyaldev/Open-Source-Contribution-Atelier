import React, { useEffect, useRef, useState, useCallback } from "react";
import { useParams } from "react-router-dom";
import { useAuth } from "../features/auth/AuthContext";
import { getAccessToken } from "../lib/authToken";
import {
  WebRTCManager,
  PeerCursor,
  PeerSelection,
} from "../lib/webrtcManager";
import { Users, Wifi, Radio, Code2, Terminal, Play } from "lucide-react";

export function StudyGroupPage() {
  const { groupId = "default-group" } = useParams<{ groupId: string }>();
  const { user } = useAuth();

  const [connectionMode, setConnectionMode] = useState<"p2p" | "relay" | "connecting">("connecting");
  const [activePeers, setActivePeers] = useState<Array<{ id: string | number; username: string }>>([]);
  const [code, setCode] = useState<string>("// Welcome to Study Group Pair Programming\n\nfunction solution() {\n  return 'Collaborate live';\n}\n");
  const [remoteCursors, setRemoteCursors] = useState<Record<string, PeerCursor>>({});
  const [remoteSelections, setRemoteSelections] = useState<Record<string, PeerSelection>>({});
  const [terminalLogs, setTerminalLogs] = useState<string[]>([
    "[System] Study group workspace ready.",
    "[System] Establishing WebRTC data channel peer connections...",
  ]);

  const webrtcManagerRef = useRef<WebRTCManager | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    // Reset room-owned state when groupId changes
    setActivePeers([]);
    setRemoteCursors({});
    setRemoteSelections({});
    setTerminalLogs([
      `[System] Entered study group room: ${groupId}`,
      "[System] Establishing WebRTC data channel peer connections...",
    ]);

    const token = getAccessToken() || undefined;
    const currentUserId = user?.id || `user_${Math.floor(Math.random() * 10000)}`;
    const currentUsername = user?.username || `Guest_${String(currentUserId).slice(0, 4)}`;

    const manager = new WebRTCManager({
      roomId: groupId,
      userId: currentUserId,
      username: currentUsername,
      token,
      onConnectionModeChange: (mode) => {
        setConnectionMode(mode);
      },
      onPeerJoin: (peerId, username) => {
        setActivePeers((prev) => {
          if (prev.some((p) => String(p.id) === String(peerId))) return prev;
          return [...prev, { id: peerId, username }];
        });
        setTerminalLogs((prev) => [...prev, `[Peer Joined] ${username} entered the session.`]);
      },
      onPeerLeave: (peerId, username) => {
        setActivePeers((prev) => prev.filter((p) => String(p.id) !== String(peerId)));
        setRemoteCursors((prev) => {
          const next = { ...prev };
          delete next[String(peerId)];
          return next;
        });
        setRemoteSelections((prev) => {
          const next = { ...prev };
          delete next[String(peerId)];
          return next;
        });
        setTerminalLogs((prev) => [...prev, `[Peer Left] ${username} left.`]);
      },
      onCursorUpdate: (cursor) => {
        setRemoteCursors((prev) => ({
          ...prev,
          [String(cursor.userId)]: cursor,
        }));
      },
      onSelectionUpdate: (selection) => {
        setRemoteSelections((prev) => ({
          ...prev,
          [String(selection.userId)]: selection,
        }));
      },
      onTerminalOutput: (output) => {
        setTerminalLogs((prev) => [...prev, `[Terminal from ${output.userId}]: ${output.data}`]);
      },
    });

    manager.connect();
    webrtcManagerRef.current = manager;

    return () => {
      manager.disconnect();
      webrtcManagerRef.current = null;
    };
  }, [groupId, user]);

  const handleCursorMove = useCallback(() => {
    if (!textareaRef.current || !webrtcManagerRef.current) return;
    const pos = textareaRef.current.selectionStart || 0;
    const endPos = textareaRef.current.selectionEnd || 0;
    const textBefore = textareaRef.current.value.substring(0, pos);
    const lines = textBefore.split("\n");
    const lineNumber = lines.length;
    const column = lines[lines.length - 1].length;

    webrtcManagerRef.current.sendCursor(lineNumber, column);

    if (endPos > pos) {
      const endText = textareaRef.current.value.substring(0, endPos);
      const endLines = endText.split("\n");
      webrtcManagerRef.current.sendSelection({
        startLine: lineNumber,
        startColumn: column,
        endLine: endLines.length,
        endColumn: endLines[endLines.length - 1].length,
      });
    }
  }, []);

  const handleExecuteCode = () => {
    try {
      // Execute the code safely in a simulated environment
      const logCapture: string[] = [];
      const customConsole = {
        log: (...args: any[]) => logCapture.push(args.map(String).join(" ")),
        error: (...args: any[]) => logCapture.push("[ERROR] " + args.map(String).join(" ")),
      };
      const runFn = new Function("console", code);
      runFn(customConsole);

      const result = logCapture.length > 0 ? logCapture.join("\n") : "Code evaluated with return value undefined.";
      const message = `Run output:\n${result}`;
      setTerminalLogs((prev) => [...prev, `[Local Execution]:\n${result}`]);
      webrtcManagerRef.current?.sendTerminalOutput(message, "stdout");
    } catch (err: any) {
      const errorMsg = `Runtime Error: ${err?.message || err}`;
      setTerminalLogs((prev) => [...prev, `[Local Execution Error]: ${errorMsg}`]);
      webrtcManagerRef.current?.sendTerminalOutput(errorMsg, "stderr");
    }
  };

  return (
    <div className="flex flex-col h-[calc(100vh-4rem)] bg-slate-950 text-slate-100 font-sans">
      {/* Top Header / Status bar */}
      <header className="flex items-center justify-between px-6 py-3 border-b border-slate-800 bg-slate-900/60 backdrop-blur">
        <div className="flex items-center space-x-3">
          <div className="p-2 bg-indigo-600/20 text-indigo-400 rounded-lg">
            <Code2 className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-semibold leading-tight">Study Group Pair Programming</h1>
            <p className="text-xs text-slate-400">Room: {groupId}</p>
          </div>
        </div>

        <div className="flex items-center space-x-4">
          <div
            className={`flex items-center space-x-2 px-3 py-1 rounded-full text-xs font-medium border ${
              connectionMode === "p2p"
                ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30"
                : connectionMode === "relay"
                ? "bg-amber-500/10 text-amber-400 border-amber-500/30"
                : "bg-slate-700/30 text-slate-400 border-slate-700"
            }`}
          >
            {connectionMode === "p2p" ? (
              <>
                <Radio className="w-3.5 h-3.5 animate-pulse text-emerald-400" />
                <span>WebRTC P2P DataChannel</span>
              </>
            ) : connectionMode === "relay" ? (
              <>
                <Wifi className="w-3.5 h-3.5 text-amber-400" />
                <span>WebSocket Relay Fallback</span>
              </>
            ) : (
              <span>Connecting...</span>
            )}
          </div>

          <div className="flex items-center space-x-1 text-xs text-slate-400">
            <Users className="w-4 h-4 mr-1 text-slate-400" />
            <span>{activePeers.length + 1} participant{activePeers.length + 1 > 1 ? "s" : ""}</span>
          </div>

          <button
            onClick={handleExecuteCode}
            className="flex items-center space-x-1.5 px-3 py-1.5 bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 text-white text-xs font-semibold rounded-md transition shadow"
          >
            <Play className="w-3.5 h-3.5" />
            <span>Run Code</span>
          </button>
        </div>
      </header>

      {/* Main Grid: Code Editor & Terminal */}
      <div className="flex-1 grid grid-cols-1 md:grid-cols-3 overflow-hidden">
        {/* Editor Area (2 cols) */}
        <div className="md:col-span-2 flex flex-col border-r border-slate-800 bg-slate-900/30">
          <div className="flex items-center justify-between px-4 py-2 border-b border-slate-800 bg-slate-900/40 text-xs text-slate-400">
            <span>solution.js</span>
            <div className="flex items-center space-x-3">
              {Object.values(remoteCursors).map((rc) => (
                <span
                  key={rc.userId}
                  className="inline-flex items-center space-x-1 text-[11px] text-indigo-300"
                >
                  <span className="w-2 h-2 rounded-full bg-indigo-500 inline-block animate-ping" />
                  <span>{rc.username} (L{rc.lineNumber}:C{rc.column})</span>
                </span>
              ))}
              {Object.values(remoteSelections).map((rs) => (
                <span
                  key={rs.userId}
                  className="inline-flex items-center space-x-1 text-[11px] text-amber-300 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20"
                >
                  <span>{rs.username}: sel L{rs.startLine}:C{rs.startColumn} → L{rs.endLine}:C{rs.endColumn}</span>
                </span>
              ))}
            </div>
          </div>
          <div className="relative flex-1 p-2">
            <textarea
              ref={textareaRef}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              onKeyUp={handleCursorMove}
              onClick={handleCursorMove}
              className="w-full h-full p-4 bg-transparent resize-none font-mono text-sm leading-relaxed outline-none text-slate-200 border-none"
              spellCheck={false}
            />
          </div>
        </div>

        {/* Terminal / Live Feed (1 col) */}
        <div className="flex flex-col bg-slate-950">
          <div className="flex items-center space-x-2 px-4 py-2 border-b border-slate-800 bg-slate-900/40 text-xs text-slate-400">
            <Terminal className="w-3.5 h-3.5" />
            <span>Ephemeral Collaborative Terminal</span>
          </div>
          <div className="flex-1 p-4 overflow-y-auto font-mono text-xs space-y-1.5 text-slate-300 whitespace-pre-wrap">
            {terminalLogs.map((log, idx) => (
              <div key={idx} className="leading-snug break-words">
                {log}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export default StudyGroupPage;
