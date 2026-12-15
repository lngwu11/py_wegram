export type LoginFlow = {
  phase?: string;
  message?: string;
  uuid?: string;
  qrBase64?: string;
  needCode?: boolean;
  wxid?: string;
  deviceId?: string;
};

export type GuardState = {
  recovering?: boolean;
  lastTrigger?: number;
};

export type StatusPayload = {
  wxid: string;
  baseurl: string;
  port: number;
  callback: string;
  login: string | null;
  lastHeartbeat: string;
  queue: number;
  deviceId: string;
  flow: LoginFlow;
  guard?: GuardState;
  sync?: { lastTs?: number; contacts?: string; groups?: string; running?: boolean };
};

export type MessageItem = {
  msg_id: string;
  from_wxid: string;
  to_wxid: string;
  sender_wxid: string;
  sender_name: string;
  contact_name: string;
  create_time: number;
  text: string;
  mediaUrl?: string;
};

export type Conversation = {
  peer: string;
  title: string;
  text: string;
  create_time: number;
  total: number;
  customName?: string;
  groupName?: string;
};

export type Contact = {
  wxId: string;
  name: string;
  isGroup: boolean;
  isReceive: boolean;
  alias?: string;
  nickname?: string;
  labelIds?: string;
};

export type GroupRow = {
  id: string;
  groupName: string;
  customName: string;
  count: number;
};

export type PluginItem = {
  id: string;
  name: string;
  enabled: boolean;
  config: Record<string, unknown>;
};
