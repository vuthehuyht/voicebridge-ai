import { beforeEach, describe, expect, it } from "vitest";
import { createListenerSubscriber } from "./listener-subscriber";

class MockSocket {
  readyState = 0;
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  constructor(
    public readonly url: string,
    public readonly protocols?: string[]
  ) {}
  send(): void {}
  close(): void {
    this.readyState = 3;
  }
}

describe("createListenerSubscriber", () => {
  let appSyncSockets: MockSocket[];
  let backendSockets: MockSocket[];

  beforeEach(() => {
    appSyncSockets = [];
    backendSockets = [];
  });

  it("uses backend /subscribe when realtime config is null", () => {
    const sub = createListenerSubscriber({
      roomId: "rm-local",
      token: "ephem-tok",
      lang: "vi-VN",
      realtime: null,
      wsBaseUrl: "ws://localhost:8000",
      webSocketFactory: (url) => {
        const s = new MockSocket(url);
        backendSockets.push(s);
        return s as unknown as WebSocket;
      },
      appSyncWebSocketFactory: (url, protocols) => {
        const s = new MockSocket(url, protocols);
        appSyncSockets.push(s);
        return s as unknown as WebSocket;
      },
    });

    sub.connect();
    expect(backendSockets).toHaveLength(1);
    expect(backendSockets[0].url).toContain("/ws/v1/rooms/rm-local/subscribe");
    expect(appSyncSockets).toHaveLength(0);
    sub.disconnect();
  });

  it("uses AppSyncEventsTransport when realtime is present and falls back to /subscribe on initial failure", () => {
    const sub = createListenerSubscriber({
      roomId: "rm-prod",
      token: "ephem-tok",
      lang: "vi-VN",
      realtime: {
        transport: "appsync",
        realtimeUrl: "wss://abc.appsync-realtime-api.ap-southeast-1.amazonaws.com/event/realtime",
        apiKey: "da2-key",
        channelPrefix: "/rooms/rm-prod/sec123",
      },
      wsBaseUrl: "wss://api.example.com",
      webSocketFactory: (url) => {
        const s = new MockSocket(url);
        backendSockets.push(s);
        return s as unknown as WebSocket;
      },
      appSyncWebSocketFactory: (url, protocols) => {
        const s = new MockSocket(url, protocols);
        appSyncSockets.push(s);
        return s as unknown as WebSocket;
      },
    });

    sub.connect();
    expect(appSyncSockets).toHaveLength(1);
    expect(backendSockets).toHaveLength(0);

    // Switch language before initial failure so fallback preserves latest language.
    sub.switchLanguage("ja-JP");

    // Simulate initial AppSync handshake failure -> seamless fallback to backend /subscribe.
    appSyncSockets[0].readyState = 1;
    appSyncSockets[0].onopen?.();
    appSyncSockets[0].onmessage?.({
      data: JSON.stringify({ type: "connection_error" }),
    } as MessageEvent);

    expect(backendSockets).toHaveLength(1);
    expect(backendSockets[0].url).toContain("/ws/v1/rooms/rm-prod/subscribe");
    expect(backendSockets[0].url).toContain("lang=ja-JP");
    sub.disconnect();
  });
});
