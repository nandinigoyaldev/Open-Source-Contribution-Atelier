/**
 * WebRTC Peer-to-Peer Data Channel Manager for Real-Time Collaborative Pair Programming.
 * Handles signaling over WebSocket, RTCDataChannel lifecycle, message dispatching,
 * and transparent fallback to WebSocket relay when WebRTC connection fails.
 */

export interface PeerCursor {
  userId: string | number;
  username: string;
  lineNumber: number;
  column: number;
  color?: string;
}

export interface PeerSelection {
  userId: string | number;
  username: string;
  startLine: number;
  startColumn: number;
  endLine: number;
  endColumn: number;
}

export interface PeerTerminalOutput {
  userId: string | number;
  data: string;
  stream?: "stdout" | "stderr";
}

export type P2PMessageType = "cursor" | "selection" | "terminal" | "custom";

export interface P2PMessage<T = any> {
  type: P2PMessageType;
  senderId: string | number;
  senderUsername?: string;
  payload: T;
  timestamp?: number;
}

export interface WebRTCManagerOptions {
  roomId: string;
  userId: string | number;
  username: string;
  token?: string;
  iceServers?: RTCIceServer[];
  signalingUrl?: string;
  onPeerJoin?: (peerId: string | number, username: string) => void;
  onPeerLeave?: (peerId: string | number, username: string) => void;
  onCursorUpdate?: (cursor: PeerCursor) => void;
  onSelectionUpdate?: (selection: PeerSelection) => void;
  onTerminalOutput?: (output: PeerTerminalOutput) => void;
  onMessage?: (message: P2PMessage) => void;
  onConnectionModeChange?: (mode: "p2p" | "relay" | "connecting") => void;
}

interface PeerConnectionState {
  pc: RTCPeerConnection;
  dataChannel: RTCDataChannel | null;
  username: string;
  isConnected: boolean;
}

export class WebRTCManager {
  private roomId: string;
  private userId: string | number;
  private username: string;
  private token?: string;
  private iceServers: RTCIceServer[];
  private signalingUrl?: string;

  private ws: WebSocket | null = null;
  private peers: Map<string, PeerConnectionState> = new Map();
  private mode: "p2p" | "relay" | "connecting" = "connecting";
  private isExplicitlyDisconnected = false;
  private offlineQueue: Array<{ payload: any }> = [];

  private onPeerJoin?: (peerId: string | number, username: string) => void;
  private onPeerLeave?: (peerId: string | number, username: string) => void;
  private onCursorUpdate?: (cursor: PeerCursor) => void;
  private onSelectionUpdate?: (selection: PeerSelection) => void;
  private onTerminalOutput?: (output: PeerTerminalOutput) => void;
  private onMessage?: (message: P2PMessage) => void;
  private onConnectionModeChange?: (mode: "p2p" | "relay" | "connecting") => void;

  constructor(options: WebRTCManagerOptions) {
    this.roomId = options.roomId;
    this.userId = options.userId;
    this.username = options.username;
    this.token = options.token;
    this.iceServers = options.iceServers || [
      { urls: "stun:stun.l.google.com:19302" },
      { urls: "stun:stun1.l.google.com:19302" },
    ];
    this.signalingUrl = options.signalingUrl;

    this.onPeerJoin = options.onPeerJoin;
    this.onPeerLeave = options.onPeerLeave;
    this.onCursorUpdate = options.onCursorUpdate;
    this.onSelectionUpdate = options.onSelectionUpdate;
    this.onTerminalOutput = options.onTerminalOutput;
    this.onMessage = options.onMessage;
    this.onConnectionModeChange = options.onConnectionModeChange;
  }

  public connect(): void {
    this.isExplicitlyDisconnected = false;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const defaultWsUrl = `${protocol}//${host}/ws/study-groups/${this.roomId}/webrtc/${
      this.token ? `?token=${encodeURIComponent(this.token)}` : ""
    }`;

    const url = this.signalingUrl || defaultWsUrl;
    const socket = new WebSocket(url);
    this.ws = socket;

    socket.onopen = () => {
      if (this.ws !== socket) return;
      this.flushOfflineQueue();
      this.checkMode();
    };

    socket.onmessage = async (event: MessageEvent) => {
      if (this.ws !== socket) return;
      try {
        const msg = JSON.parse(event.data);
        await this.handleSignalingMessage(msg);
      } catch (err) {
        console.error("Failed to parse signaling message:", err);
      }
    };

    socket.onerror = (err) => {
      if (this.ws !== socket) return;
      console.warn("WebSocket signaling error:", err);
    };

    socket.onclose = () => {
      if (this.ws !== socket) return;
      if (this.isExplicitlyDisconnected) {
        this.updateMode("connecting");
      } else {
        this.checkMode();
      }
    };
  }

  public disconnect(): void {
    this.isExplicitlyDisconnected = true;
    this.offlineQueue = [];

    this.peers.forEach((peer) => {
      if (peer.dataChannel) {
        peer.dataChannel.close();
      }
      peer.pc.close();
    });
    this.peers.clear();

    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
    this.updateMode("connecting");
  }

  public sendCursor(lineNumber: number, column: number, color?: string): void {
    const cursor: PeerCursor = {
      userId: this.userId,
      username: this.username,
      lineNumber,
      column,
      color,
    };
    this.broadcastMessage({
      type: "cursor",
      senderId: this.userId,
      senderUsername: this.username,
      payload: cursor,
      timestamp: Date.now(),
    });
  }

  public sendSelection(selection: Omit<PeerSelection, "userId" | "username">): void {
    const sel: PeerSelection = {
      userId: this.userId,
      username: this.username,
      ...selection,
    };
    this.broadcastMessage({
      type: "selection",
      senderId: this.userId,
      senderUsername: this.username,
      payload: sel,
      timestamp: Date.now(),
    });
  }

  public sendTerminalOutput(data: string, stream: "stdout" | "stderr" = "stdout"): void {
    const out: PeerTerminalOutput = {
      userId: this.userId,
      data,
      stream,
    };
    this.broadcastMessage({
      type: "terminal",
      senderId: this.userId,
      senderUsername: this.username,
      payload: out,
      timestamp: Date.now(),
    });
  }

  public broadcastMessage<T = any>(message: P2PMessage<T>): void {
    const serialized = JSON.stringify(message);
    const failedPeers: string[] = [];
    const successfulPeers: string[] = [];

    this.peers.forEach((peer, peerId) => {
      if (peer.dataChannel && peer.dataChannel.readyState === "open") {
        try {
          peer.dataChannel.send(serialized);
          successfulPeers.push(peerId);
        } catch (e) {
          console.warn(`P2P send failed to ${peer.username}, will fallback to relay`, e);
          failedPeers.push(peerId);
        }
      } else {
        failedPeers.push(peerId);
      }
    });

    // Relay targeted to failed peers, or broadcast if no active peers
    if (this.peers.size === 0) {
      this.sendRelayMessage(message);
    } else {
      failedPeers.forEach((targetPeerId) => {
        this.sendRelayMessage(message, targetPeerId);
      });
    }
  }

  private sendRelayMessage(message: P2PMessage, targetPeerId?: string): void {
    const payload = {
      action: message.type,
      target_peer_id: targetPeerId,
      data: message.payload,
    };
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    } else if (!this.isExplicitlyDisconnected) {
      this.offlineQueue.push({ payload });
    }
  }

  private flushOfflineQueue(): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    while (this.offlineQueue.length > 0) {
      const item = this.offlineQueue.shift();
      if (item) {
        this.ws.send(JSON.stringify(item.payload));
      }
    }
  }

  private async handleSignalingMessage(msg: any): Promise<void> {
    const type = msg.type;

    if (type === "peer_joined") {
      const peerId = String(msg.user_id);
      const peerUsername = msg.username || `User_${peerId}`;
      if (peerId === String(this.userId)) return;

      this.onPeerJoin?.(msg.user_id, peerUsername);
      await this.initiatePeerConnection(peerId, peerUsername);
    } else if (type === "peer_left") {
      const peerId = String(msg.user_id);
      const peer = this.peers.get(peerId);
      if (peer) {
        if (peer.dataChannel) peer.dataChannel.close();
        peer.pc.close();
        this.peers.delete(peerId);
      }
      this.onPeerLeave?.(msg.user_id, msg.username);
      this.checkMode();
    } else if (type === "webrtc_signal") {
      const senderId = String(msg.sender_id || msg.user_id);
      const senderUsername = msg.sender_username || `User_${senderId}`;
      if (senderId === String(this.userId)) return;

      if (msg.action === "offer") {
        await this.handleOffer(senderId, senderUsername, msg.data);
      } else if (msg.action === "answer") {
        await this.handleAnswer(senderId, msg.data);
      } else if (msg.action === "ice-candidate") {
        await this.handleIceCandidate(senderId, msg.data);
      }
    } else if (type === "fallback_relay") {
      const senderId = msg.sender_id;
      if (String(senderId) === String(this.userId)) return;

      const p2pMsg: P2PMessage = {
        type: msg.action,
        senderId,
        senderUsername: msg.sender_username,
        payload: msg.data,
      };
      this.dispatchIncomingMessage(p2pMsg);
    }
  }

  private async initiatePeerConnection(peerId: string, peerUsername: string): Promise<void> {
    const pc = this.createPeerConnection(peerId, peerUsername);
    const dc = pc.createDataChannel("pair-programming", { ordered: true });
    this.setupDataChannel(peerId, dc);

    this.peers.set(peerId, {
      pc,
      dataChannel: dc,
      username: peerUsername,
      isConnected: false,
    });

    try {
      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);

      this.sendSignaling({
        action: "offer",
        target_peer_id: peerId,
        data: offer,
      });
    } catch (err) {
      console.error(`Failed to create offer for ${peerId}:`, err);
    }
  }

  private async handleOffer(peerId: string, peerUsername: string, offer: RTCSessionDescriptionInit): Promise<void> {
    let peer = this.peers.get(peerId);
    if (!peer) {
      this.onPeerJoin?.(peerId, peerUsername);
      const pc = this.createPeerConnection(peerId, peerUsername);
      peer = {
        pc,
        dataChannel: null,
        username: peerUsername,
        isConnected: false,
      };
      this.peers.set(peerId, peer);
    }

    try {
      await peer.pc.setRemoteDescription(new RTCSessionDescription(offer));
      const answer = await peer.pc.createAnswer();
      await peer.pc.setLocalDescription(answer);

      this.sendSignaling({
        action: "answer",
        target_peer_id: peerId,
        data: answer,
      });
    } catch (err) {
      console.error(`Failed to handle offer from ${peerId}:`, err);
    }
  }

  private async handleAnswer(peerId: string, answer: RTCSessionDescriptionInit): Promise<void> {
    const peer = this.peers.get(peerId);
    if (!peer) return;

    try {
      await peer.pc.setRemoteDescription(new RTCSessionDescription(answer));
    } catch (err) {
      console.error(`Failed to set remote description answer from ${peerId}:`, err);
    }
  }

  private async handleIceCandidate(peerId: string, candidate: RTCIceCandidateInit): Promise<void> {
    const peer = this.peers.get(peerId);
    if (!peer) return;

    try {
      await peer.pc.addIceCandidate(new RTCIceCandidate(candidate));
    } catch (err) {
      console.warn(`Failed to add ICE candidate from ${peerId}:`, err);
    }
  }

  private createPeerConnection(peerId: string, peerUsername: string): RTCPeerConnection {
    const pc = new RTCPeerConnection({ iceServers: this.iceServers });

    pc.onicecandidate = (event) => {
      if (event.candidate) {
        this.sendSignaling({
          action: "ice-candidate",
          target_peer_id: peerId,
          data: event.candidate,
        });
      }
    };

    pc.ondatachannel = (event) => {
      const dc = event.channel;
      const peer = this.peers.get(peerId);
      if (peer) {
        peer.dataChannel = dc;
      }
      this.setupDataChannel(peerId, dc);
    };

    pc.oniceconnectionstatechange = () => {
      const state = pc.iceConnectionState;
      const peer = this.peers.get(peerId);
      if (peer) {
        peer.isConnected = state === "connected" || state === "completed";
      }
      this.checkMode();
    };

    return pc;
  }

  private setupDataChannel(peerId: string, dc: RTCDataChannel): void {
    dc.onopen = () => {
      const peer = this.peers.get(peerId);
      if (peer) {
        peer.isConnected = true;
      }
      this.checkMode();
    };

    dc.onclose = () => {
      const peer = this.peers.get(peerId);
      if (peer) {
        peer.isConnected = false;
      }
      this.checkMode();
    };

    dc.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data) as P2PMessage;
        this.dispatchIncomingMessage(msg);
      } catch (err) {
        console.error("Failed to parse P2P message:", err);
      }
    };
  }

  private dispatchIncomingMessage(msg: P2PMessage): void {
    if (msg.type === "cursor") {
      this.onCursorUpdate?.(msg.payload as PeerCursor);
    } else if (msg.type === "selection") {
      this.onSelectionUpdate?.(msg.payload as PeerSelection);
    } else if (msg.type === "terminal") {
      this.onTerminalOutput?.(msg.payload as PeerTerminalOutput);
    }
    this.onMessage?.(msg);
  }

  private sendSignaling(payload: { action: string; target_peer_id?: string; data: any }): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    } else if (!this.isExplicitlyDisconnected) {
      this.offlineQueue.push({ payload });
    }
  }

  private checkMode(): void {
    if (this.hasActiveP2P()) {
      this.updateMode("p2p");
    } else if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.updateMode("relay");
    } else {
      this.updateMode("connecting");
    }
  }

  private updateMode(newMode: "p2p" | "relay" | "connecting"): void {
    if (this.mode !== newMode) {
      this.mode = newMode;
      this.onConnectionModeChange?.(newMode);
    }
  }

  public getConnectionMode(): "p2p" | "relay" | "connecting" {
    return this.mode;
  }

  public hasActiveP2P(): boolean {
    for (const peer of this.peers.values()) {
      if (peer.isConnected && peer.dataChannel && peer.dataChannel.readyState === "open") {
        return true;
      }
    }
    return false;
  }

  public getConnectedPeers(): string[] {
    const connected: string[] = [];
    this.peers.forEach((peer, id) => {
      if (peer.isConnected) {
        connected.push(id);
      }
    });
    return connected;
  }
}
