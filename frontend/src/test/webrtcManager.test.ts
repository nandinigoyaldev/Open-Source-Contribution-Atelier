import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { WebRTCManager } from "../lib/webrtcManager";

describe("WebRTCManager", () => {
  let mockWebSocket: any;
  let mockPeerConnection: any;
  let mockDataChannel: any;

  beforeEach(() => {
    // Mock WebSocket with OPEN static property
    mockWebSocket = {
      send: vi.fn(),
      close: vi.fn(),
      readyState: 1, // WebSocket.OPEN
    };
    const mockWsConstructor = vi.fn().mockImplementation(() => mockWebSocket);
    (mockWsConstructor as any).OPEN = 1;
    (mockWsConstructor as any).CONNECTING = 0;
    (mockWsConstructor as any).CLOSING = 2;
    (mockWsConstructor as any).CLOSED = 3;

    vi.stubGlobal("WebSocket", mockWsConstructor);

    // Mock RTCDataChannel
    mockDataChannel = {
      send: vi.fn(),
      close: vi.fn(),
      readyState: "open",
      onopen: null,
      onclose: null,
      onmessage: null,
    };

    // Mock RTCPeerConnection
    mockPeerConnection = {
      createDataChannel: vi.fn().mockReturnValue(mockDataChannel),
      createOffer: vi.fn().mockResolvedValue({ type: "offer", sdp: "offer_sdp" }),
      createAnswer: vi.fn().mockResolvedValue({ type: "answer", sdp: "answer_sdp" }),
      setLocalDescription: vi.fn().mockResolvedValue(undefined),
      setRemoteDescription: vi.fn().mockResolvedValue(undefined),
      addIceCandidate: vi.fn().mockResolvedValue(undefined),
      close: vi.fn(),
      iceConnectionState: "connected",
      onicecandidate: null,
      ondatachannel: null,
      oniceconnectionstatechange: null,
    };

    global.RTCPeerConnection = vi
      .fn()
      .mockImplementation(() => mockPeerConnection) as any;
    global.RTCSessionDescription = vi
      .fn()
      .mockImplementation((desc) => desc) as any;
    global.RTCIceCandidate = vi.fn().mockImplementation((cand) => cand) as any;
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("should initialize websocket connection on connect()", () => {
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
    });

    manager.connect();
    expect(global.WebSocket).toHaveBeenCalled();
  });

  it("should initiate offer and data channel when peer_joined message received", async () => {
    const onPeerJoin = vi.fn();
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
      onPeerJoin,
    });

    manager.connect();

    const peerJoinedMsg = {
      data: JSON.stringify({
        type: "peer_joined",
        user_id: "user-2",
        username: "bob",
      }),
    };

    await mockWebSocket.onmessage(peerJoinedMsg);

    expect(onPeerJoin).toHaveBeenCalledWith("user-2", "bob");
    expect(mockPeerConnection.createDataChannel).toHaveBeenCalledWith(
      "pair-programming",
      { ordered: true }
    );
    expect(mockPeerConnection.createOffer).toHaveBeenCalled();
    expect(mockWebSocket.send).toHaveBeenCalledWith(
      expect.stringContaining('"action":"offer"')
    );
  });

  it("should respond with answer when offer signal received", async () => {
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-2",
      username: "bob",
    });

    manager.connect();

    const offerSignal = {
      data: JSON.stringify({
        type: "webrtc_signal",
        action: "offer",
        sender_id: "user-1",
        sender_username: "alice",
        data: { type: "offer", sdp: "offer_sdp" },
      }),
    };

    await mockWebSocket.onmessage(offerSignal);

    expect(mockPeerConnection.setRemoteDescription).toHaveBeenCalled();
    expect(mockPeerConnection.createAnswer).toHaveBeenCalled();
    expect(mockWebSocket.send).toHaveBeenCalledWith(
      expect.stringContaining('"action":"answer"')
    );
  });

  it("should transmit cursor updates over RTCDataChannel when channel is open", async () => {
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
    });

    manager.connect();

    await mockWebSocket.onmessage({
      data: JSON.stringify({
        type: "peer_joined",
        user_id: "user-2",
        username: "bob",
      }),
    });

    manager.sendCursor(12, 4);

    expect(mockDataChannel.send).toHaveBeenCalledWith(
      expect.stringContaining('"type":"cursor"')
    );
    expect(mockDataChannel.send).toHaveBeenCalledWith(
      expect.stringContaining('"lineNumber":12')
    );
  });

  it("should fallback transparently to websocket relay when P2P data channel fails or is not connected", () => {
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
    });

    manager.connect();

    manager.sendTerminalOutput("test output error", "stderr");

    expect(mockWebSocket.send).toHaveBeenCalledWith(
      expect.stringContaining('"action":"terminal"')
    );
    expect(mockWebSocket.send).toHaveBeenCalledWith(
      expect.stringContaining('"data":"test output error"')
    );
  });

  it("should dispatch incoming cursor updates to onCursorUpdate callback", () => {
    const onCursorUpdate = vi.fn();
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
      onCursorUpdate,
    });

    manager.connect();

    mockWebSocket.onmessage({
      data: JSON.stringify({
        type: "fallback_relay",
        action: "cursor",
        sender_id: "user-2",
        sender_username: "bob",
        data: {
          userId: "user-2",
          username: "bob",
          lineNumber: 42,
          column: 10,
        },
      }),
    });

    expect(onCursorUpdate).toHaveBeenCalledWith({
      userId: "user-2",
      username: "bob",
      lineNumber: 42,
      column: 10,
    });
  });

  it("should close peer connections and channels on disconnect()", async () => {
    const manager = new WebRTCManager({
      roomId: "room-101",
      userId: "user-1",
      username: "alice",
    });

    manager.connect();

    await mockWebSocket.onmessage({
      data: JSON.stringify({
        type: "peer_joined",
        user_id: "user-2",
        username: "bob",
      }),
    });

    manager.disconnect();

    expect(mockDataChannel.close).toHaveBeenCalled();
    expect(mockPeerConnection.close).toHaveBeenCalled();
    expect(mockWebSocket.close).toHaveBeenCalled();
  });
});
